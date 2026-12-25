"""Paczka wdrożeniowa na serwer – bez sekretów.

    python scripts/paczka.py

Bierze pliki z ostatniego commita (bez arkusza XLSX) i dokłada config/config.yaml
oraz data/jira_map.json. Przerywa, jeśli w środku znajdzie cokolwiek wyglądającego na token
albo wartość sekretu z .env.
"""

from __future__ import annotations

import hashlib
import io
import re
import subprocess
import sys
import zipfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

PREFIX = "meczydupek/"
EXTRA = ["config/config.yaml", "data/jira_map.json"]
TOKEN_PATTERNS = [
    re.compile(rb"[MNO][A-Za-z\d_-]{23,28}\.[\w-]{6}\.[\w-]{27,}"),  # token bota Discorda
    re.compile(rb"AT[AS]TT3[A-Za-z0-9_\-=]{20,}"),  # tokeny API Atlassian
]


def git(*args: str) -> bytes:
    return subprocess.run(["git", "-C", str(ROOT), *args], check=True, capture_output=True).stdout


def secret_values() -> list[bytes]:
    from app.config import env_file

    path = env_file()
    values = []
    if path:
        for line in path.read_text(encoding="utf-8").splitlines():
            name, _, value = line.partition("=")
            if name.strip() in ("JIRA_TOKEN", "DISCORD_TOKEN") and len(value.strip()) >= 8:
                values.append(value.strip().encode())
    return values


def leaks(data: bytes, values: list[bytes]) -> bool:
    return any(p.search(data) for p in TOKEN_PATTERNS) or any(v in data for v in values)


def main() -> int:
    if git("status", "--porcelain").strip():
        print("UWAGA: są niezatwierdzone zmiany – paczka zawiera tylko ostatni commit.")
    archive = zipfile.ZipFile(io.BytesIO(git("archive", "--format=zip", f"--prefix={PREFIX}", "HEAD")))
    entries: dict[str, bytes] = {i.filename: archive.read(i) for i in archive.infolist() if not i.is_dir()}
    for relative in EXTRA:
        path = ROOT / relative
        if path.exists():
            entries[PREFIX + relative] = path.read_bytes()
        else:
            print(f"Brak (pominięto): {relative}")
    if PREFIX + "config/config.yaml" not in entries:
        print("Brak config/config.yaml – paczka nie miałaby konfiguracji.", file=sys.stderr)
        return 1

    values = secret_values()
    bad = [name for name, data in entries.items() if Path(name).name == ".env" or leaks(data, values)]
    if bad:
        print("PRZERWANO – możliwe sekrety w plikach: " + ", ".join(sorted(bad)), file=sys.stderr)
        return 1

    target = ROOT / "dist" / f"meczydupek_{datetime.now():%Y-%m-%d_%H%M}.zip"
    target.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as output:
        for name in sorted(entries):
            output.writestr(name, entries[name])
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    commit = git("rev-parse", "--short", "HEAD").decode().strip()
    print(f"Paczka: {target}")
    print(f"Commit {commit}, plików: {len(entries)}, SHA-256: {digest}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
