"""Odczyt jednego dokumentu w osobnym procesie, z limitem czasu, pamięci i długości tekstu.

Uszkodzony albo spreparowany plik (np. arkusz, który w 5 KB deklaruje biliardy wierszy) nie zatrzyma bota i nie zajmie
mu pamięci: przerwany zostaje tylko ten proces, a plik dostaje stan „nie udało się odczytać”.

    python -m app.ai.reader PLIK    # tekst dokumentu (UTF-8) na wyjściu
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from .documents import PLAIN, extract_text

TIME_LIMIT = 60  # sekund na plik; zwykły dokument czyta się poniżej sekundy
MEMORY_LIMIT = 1536 * 1024 * 1024
TEXT_LIMIT = 5_000_000  # znaków, czyli kilka tysięcy stron
ROOT = Path(__file__).resolve().parents[2]


class Unreadable(Exception):
    pass


def read_document(path: Path, seconds: float = TIME_LIMIT) -> str:
    if path.suffix.lower() in PLAIN:
        text = extract_text(path)
    else:
        # Proces czytający cudze pliki nie dostaje tokenów bota.
        env = {name: value for name, value in os.environ.items() if not name.upper().endswith("TOKEN")}
        try:
            done = subprocess.run(
                [sys.executable, "-m", "app.ai.reader", str(path.resolve())],
                cwd=ROOT, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=seconds,
            )
        except subprocess.TimeoutExpired:
            raise Unreadable(f"limit czasu: {seconds:g} s") from None
        if done.returncode:
            reason = done.stderr.decode("utf-8", "replace").strip().splitlines()
            raise Unreadable(reason[-1][:200] if reason else f"kod {done.returncode}")
        text = done.stdout.decode("utf-8")
    if len(text) > TEXT_LIMIT:
        raise Unreadable("tekst ponad limit")
    return text


def main(path: str) -> None:
    try:
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (MEMORY_LIMIT, MEMORY_LIMIT))
    except ImportError:  # Windows: zostają limit czasu i długości
        pass
    text = extract_text(Path(path))
    if len(text) > TEXT_LIMIT:
        sys.exit("tekst ponad limit")
    sys.stdout.buffer.write(text.encode("utf-8", "replace"))


if __name__ == "__main__":
    main(sys.argv[1])
