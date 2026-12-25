"""Okienko do wpisania tokenów Jiry i Discorda do pliku .env.

    python scripts/tokeny.py             # okienko
    python scripts/tokeny.py --sprawdz   # tylko test tokenów z .env (bez okienka)

Tokeny zapisują się do tego samego pliku, z którego czyta je bot (app.config.env_file: MECZYDUPEK_ENV,
~/.meczydupek/.env albo .env w katalogu bota); gdy żadnego jeszcze nie ma – do ~/.meczydupek/.env.
Wartości nie są nigdzie wypisywane.
Po udanym teście w config.yaml uzupełnia się data wygaśnięcia tokenu Jiry i ID Discorda koordynacji.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import ssl
import sys
import threading
import webbrowser
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import httpx  # noqa: E402

from app.config import Config, config_path, env_file, load_config, parse_date_pl  # noqa: E402
from app.jira_client import JiraAuthError, JiraClient, JiraError  # noqa: E402


def env_path() -> Path:
    """Plik .env bota; wskazany w MECZYDUPEK_ENV obowiązuje także wtedy, gdy jeszcze go nie ma."""
    explicit = os.environ.get("MECZYDUPEK_ENV")
    if explicit:
        return Path(explicit)
    return env_file() or Path.home() / ".meczydupek" / ".env"


ENV_PATH = env_path()
STATUS_PATH = ENV_PATH.with_name("tokeny_status.json")
DISCORD_APP_ID = "……"  # ID aplikacji bota (Discord Developer Portal)
# Strony, na których tworzy się tokeny (adresy nie są sekretami).
JIRA_PAGE = "https://admin.atlassian.com/"  # Katalog → Konta usług → konto bota
DISCORD_PAGE = f"https://discord.com/developers/applications/{DISCORD_APP_ID}/bot"

JIRA_STEPS = (
    "1. „Tworzenie danych uwierzytelniających” → wybierz „API token” → Dalej\n"
    "2. Nazwa: meczydupek-bot, ważność: 365 dni\n"
    "3. Zakresy Jira: read:jira-work, write:jira-work, read:jira-user\n"
    "4. Utwórz → Kopiuj → wklej poniżej (Ctrl+V)"
)
DISCORD_STEPS = "1. „Zresetuj token” → potwierdź (ew. kod 2FA)\n2. „Kopiuj” → wklej poniżej (Ctrl+V)"


def read_env() -> dict[str, str]:
    values: dict[str, str] = {}
    if ENV_PATH.exists():
        for line in ENV_PATH.read_text(encoding="utf-8").splitlines():
            name, sep, value = line.partition("=")
            if sep and not name.lstrip().startswith("#"):
                values[name.strip()] = value.strip()
    return values


def write_env(changes: dict[str, str]) -> None:
    """Podmienia tylko wskazane linie; reszta pliku bez zmian."""
    lines = ENV_PATH.read_text(encoding="utf-8").splitlines() if ENV_PATH.exists() else []
    for name, value in changes.items():
        for index, line in enumerate(lines):
            if re.match(rf"^\s*{name}\s*=", line):
                lines[index] = f"{name}={value}"
                break
        else:
            lines.append(f"{name}={value}")
    ENV_PATH.parent.mkdir(parents=True, exist_ok=True)
    temp = ENV_PATH.with_suffix(".tmp")
    temp.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.replace(temp, ENV_PATH)


def clean(value: str) -> str:
    return value.strip().strip("\"'").strip()


def test_jira(cfg: Config, token: str) -> tuple[bool, str]:
    if not token:
        return False, "brak tokenu"
    try:
        client = JiraClient(cfg.jira.base_url, token)
        project = client.project(cfg.jira.project_key)
        client.close()
    except JiraAuthError as exc:
        return False, f"token odrzucony ({exc.status}) – sprawdź zakresy i czy to token konta „Męczydupek”"
    except JiraError as exc:
        return False, f"błąd {exc.status or 'połączenia'}"
    return True, f"OK – widzi projekt {project.get('key')}"


def test_discord(token: str) -> tuple[bool, str, str | None]:
    if not token:
        return False, "brak tokenu", None
    try:
        response = httpx.get(
            "https://discord.com/api/v10/oauth2/applications/@me",
            headers={"Authorization": f"Bot {token}"},
            verify=ssl.create_default_context(),
            timeout=20,
        )
    except httpx.HTTPError as exc:
        return False, f"błąd połączenia ({type(exc).__name__})", None
    if response.status_code == 401:
        return False, "token odrzucony (401) – zresetuj i wklej ponownie", None
    if response.status_code != 200:
        return False, f"błąd {response.status_code}", None
    data = response.json()
    if str(data.get("id")) != DISCORD_APP_ID:
        return False, "to token innej aplikacji niż „Męczydupek”", None
    team = data.get("team") or {}
    owner = team.get("owner_user_id") or (data.get("owner") or {}).get("id")
    return True, f"OK – bot „{data.get('name')}”", str(owner) if owner else None


def update_config(owner_id: str | None, expires: date | None) -> list[str]:
    """Uzupełnia config.yaml tylko tam, gdzie trzeba; przed zapisem sprawdza poprawność."""
    path = config_path()
    text = path.read_text(encoding="utf-8")
    cfg = load_config(path)
    done = []
    if expires:
        text, count = re.subn(
            r'(?m)^(\s*token_expires:\s*)"[^"]*"', rf'\g<1>"{expires:%d/%m/%Y}"', text, count=1
        )
        if count:
            done.append("data wygaśnięcia tokenu Jiry")
    if owner_id and not cfg.people[cfg.coordinator].discord_id:
        text, count = re.subn(
            rf'(?m)^(\s*{re.escape(cfg.coordinator)}:\s*\{{[^}}]*discord_id:\s*)"[^"]*"', rf"\g<1>{int(owner_id)}", text
        )
        if count:
            done.append("ID Discorda koordynacji")
    temp = path.with_suffix(".tmp")
    temp.write_text(text, encoding="utf-8")
    try:
        load_config(temp)
        os.replace(temp, path)
    finally:
        if temp.exists():
            temp.unlink()
    return done


def check_and_record(expires: date | None) -> tuple[bool, list[str]]:
    cfg = load_config()
    values = read_env()
    jira_ok, jira_text = test_jira(cfg, values.get("JIRA_TOKEN", ""))
    discord_ok, discord_text, owner = test_discord(values.get("DISCORD_TOKEN", ""))
    updated = update_config(owner if discord_ok else None, expires if jira_ok else None)
    cfg = load_config()
    STATUS_PATH.parent.mkdir(parents=True, exist_ok=True)
    STATUS_PATH.write_text(
        json.dumps(
            {
                "czas": datetime.now().isoformat(timespec="seconds"),
                "jira": "ok" if jira_ok else jira_text,
                "discord": "ok" if discord_ok else discord_text,
                "id_koordynacji": bool(cfg.people[cfg.coordinator].discord_id),
                "token_jiry_wazny_do": f"{cfg.jira.token_expires:%d/%m/%Y}" if cfg.jira.token_expires else None,
            },
            ensure_ascii=False,
            indent=1,
        ),
        encoding="utf-8",
    )
    lines = [f"Jira: {jira_text}", f"Discord: {discord_text}"]
    if updated:
        lines.append("Uzupełniono w config.yaml: " + ", ".join(updated))
    return jira_ok and discord_ok, lines


def window() -> None:
    import tkinter as tk
    from tkinter import ttk

    root = tk.Tk()
    root.title("Męczydupek – tokeny")
    root.attributes("-topmost", True)
    root.after(1500, lambda: root.attributes("-topmost", False))
    frame = ttk.Frame(root, padding=16)
    frame.grid()

    def label(text: str, row: int, *, bold: bool = False) -> None:
        font = ("Segoe UI", 10, "bold") if bold else ("Segoe UI", 9)
        ttk.Label(frame, text=text, font=font, wraplength=560, justify="left").grid(
            row=row, column=0, columnspan=2, sticky="w", pady=(4, 2)
        )

    label("Token to hasło programu: jedno dla Jiry, jedno dla Discorda. Każdy widać tylko raz – skopiuj i wklej.", 0)
    label(f"Zapis: {ENV_PATH}", 1)

    label("Token Jiry", 2, bold=True)
    label(JIRA_STEPS, 3)
    ttk.Button(frame, text="Otwórz stronę Jiry", command=lambda: webbrowser.open(JIRA_PAGE)).grid(row=4, column=0, sticky="w")
    jira_entry = ttk.Entry(frame, show="•", width=80)
    jira_entry.grid(row=5, column=0, columnspan=2, sticky="we", pady=4)
    ttk.Label(frame, text="Ważny do (DD/MM/RRRR):").grid(row=6, column=0, sticky="w")
    expires_entry = ttk.Entry(frame, width=14)
    expires_entry.insert(0, f"{date.today() + timedelta(days=365):%d/%m/%Y}")
    expires_entry.grid(row=6, column=1, sticky="w")

    label("Token Discorda", 7, bold=True)
    label(DISCORD_STEPS, 8)
    ttk.Button(frame, text="Otwórz stronę Discorda", command=lambda: webbrowser.open(DISCORD_PAGE)).grid(row=9, column=0, sticky="w")
    discord_entry = ttk.Entry(frame, show="•", width=80)
    discord_entry.grid(row=10, column=0, columnspan=2, sticky="we", pady=4)

    status = tk.StringVar(value="Puste pole = zostaje to, co już zapisane.")
    ttk.Label(frame, textvariable=status, wraplength=560, justify="left").grid(row=12, column=0, columnspan=2, sticky="w", pady=8)
    save_button = ttk.Button(frame, text="Zapisz i sprawdź")
    save_button.grid(row=11, column=0, sticky="w", pady=(10, 0))

    def finished(ok: bool, lines: list[str]) -> None:
        save_button.state(["!disabled"])
        if ok:
            lines.append("Gotowe. Zamknij okno. (Schowek wyczyszczony.)")
            root.clipboard_clear()
        else:
            lines.append("Popraw to, co odrzucone, i kliknij ponownie.")
        status.set("\n".join(lines))

    def save() -> None:
        changes = {}
        for name, entry in (("JIRA_TOKEN", jira_entry), ("DISCORD_TOKEN", discord_entry)):
            value = clean(entry.get())
            if value:
                if any(c.isspace() for c in value):
                    status.set("Token nie może mieć spacji ani nowych linii – skopiuj go jeszcze raz.")
                    return
                changes[name] = value
        expires_text = expires_entry.get().strip()
        try:
            expires = parse_date_pl(expires_text) if expires_text else None
        except ValueError:
            status.set("Datę podaj jako DD/MM/RRRR.")
            return
        if changes:
            write_env(changes)
        jira_entry.delete(0, tk.END)
        discord_entry.delete(0, tk.END)
        save_button.state(["disabled"])
        status.set("Sprawdzam połączenia…")

        def work() -> None:
            try:
                ok, lines = check_and_record(expires if "JIRA_TOKEN" in changes else None)
            except Exception as exc:  # bez szczegółów, żeby nic wrażliwego nie trafiło na ekran
                ok, lines = False, [f"Błąd: {type(exc).__name__}"]
            root.after(0, finished, ok, lines)

        threading.Thread(target=work, daemon=True).start()

    save_button.configure(command=save)
    root.mainloop()


def main() -> int:
    parser = argparse.ArgumentParser(description="Tokeny Męczydupka")
    parser.add_argument("--sprawdz", action="store_true", help="test tokenów z .env bez okienka")
    args = parser.parse_args()
    if args.sprawdz:
        ok, lines = check_and_record(None)
        print("\n".join(lines))
        return 0 if ok else 1
    window()
    return 0


if __name__ == "__main__":
    sys.exit(main())
