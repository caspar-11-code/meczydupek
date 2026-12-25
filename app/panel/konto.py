"""Konta administratorów panelu – tylko z wiersza poleceń na serwerze, nigdy przez stronę.

    python -m app.panel.konto dodaj LOGIN      # nowe konto; hasło (min. 12 znaków) wpisuje się dwa razy
    python -m app.panel.konto haslo LOGIN      # nowe hasło (wylogowuje sesje tego konta)
    python -m app.panel.konto usun LOGIN
    python -m app.panel.konto lista
    python -m app.panel.konto odblokuj LOGIN   # kasuje nieudane próby logowania (blokada po 5 próbach na 15 min)

W kontenerze: docker compose --profile panel run --rm panel python -m app.panel.konto dodaj admin
"""

from __future__ import annotations

import argparse
import getpass
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

from . import auth
from .db import PanelDB
from .settings import PanelSettings


def ask_password() -> str:
    first = getpass.getpass("Hasło (min. 12 znaków): ")
    second = getpass.getpass("Powtórz hasło: ")
    if first != second:
        raise auth.AuthError("Hasła się różnią.")
    auth.check_password(first)
    return first


def main(argv: list[str] | None = None, db: PanelDB | None = None, password: str | None = None) -> int:
    parser = argparse.ArgumentParser(description="Konta administratorów panelu Męczydupka")
    parser.add_argument("polecenie", choices=["dodaj", "haslo", "usun", "lista", "odblokuj"])
    parser.add_argument("login", nargs="?")
    args = parser.parse_args(argv)
    db = db or PanelDB(PanelSettings.from_env().panel_db)
    now = datetime.now(ZoneInfo("Europe/Warsaw"))
    try:
        if args.polecenie == "lista":
            rows = db.admins()
            for login, created, changed in rows:
                print(f"{login}  (założone {created[:10]}, hasło zmienione {changed[:10]})")
            if not rows:
                print("Brak kont. Załóż: python -m app.panel.konto dodaj LOGIN")
            return 0
        login = auth.check_login_name(args.login or "")
        exists = db.admin_hash(login) is not None
        if args.polecenie == "dodaj":
            if exists:
                raise auth.AuthError(f"Konto {login} już jest – zmiana hasła: haslo {login}")
            db.set_admin(login, auth.hash_password(password or ask_password()), now)
            db.log(now, login, None, "account_add", {"via": "konsola"})
            print(f"Konto {login} założone.")
        elif args.polecenie == "haslo":
            if not exists:
                raise auth.AuthError(f"Nie ma konta {login}.")
            db.set_admin(login, auth.hash_password(password or ask_password()), now)
            db.execute("DELETE FROM sessions WHERE login = ?", (login,))
            db.log(now, login, None, "account_password", {"via": "konsola"})
            print(f"Hasło konta {login} zmienione, sesje wylogowane.")
        elif args.polecenie == "usun":
            if not db.remove_admin(login):
                raise auth.AuthError(f"Nie ma konta {login}.")
            db.log(now, login, None, "account_remove", {"via": "konsola"})
            print(f"Konto {login} usunięte.")
        elif args.polecenie == "odblokuj":
            count = auth.unlock(db, login)
            db.log(now, login, None, "account_unlock", {"via": "konsola", "attempts": count})
            print(f"Odblokowane ({count} nieudanych prób skasowanych).")
    except auth.AuthError as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
