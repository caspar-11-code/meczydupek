"""Logowanie do panelu: hasła argon2, limit prób z blokadą, sesje po stronie serwera, CSRF."""

from __future__ import annotations

import hashlib
import re
import secrets
from datetime import datetime, timedelta

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from .db import PanelDB, iso

MIN_PASSWORD = 12
MAX_FAILURES = 5  # nieudanych prób w oknie → blokada
FAILURE_WINDOW = timedelta(minutes=15)
SESSION_MAX_AGE = timedelta(hours=12)
LOGIN_RE = re.compile(r"[a-z0-9][a-z0-9._-]{1,31}")

_hasher = PasswordHasher()
# Skrót dla nieistniejącego konta – weryfikacja trwa tyle samo, więc czas odpowiedzi nie zdradza loginów.
_DUMMY = _hasher.hash(secrets.token_urlsafe(16))


class AuthError(Exception):
    pass


def check_login_name(login: str) -> str:
    login = (login or "").strip().lower()
    if not LOGIN_RE.fullmatch(login):
        raise AuthError("Login: 2–32 znaki, małe litery, cyfry, kropka, myślnik, podkreślnik.")
    return login


def check_password(password: str) -> None:
    if len(password or "") < MIN_PASSWORD:
        raise AuthError(f"Hasło musi mieć co najmniej {MIN_PASSWORD} znaków.")


def hash_password(password: str) -> str:
    check_password(password)
    return _hasher.hash(password)


def verify_password(db: PanelDB, login: str, password: str) -> bool:
    stored = db.admin_hash(login)
    try:
        return _hasher.verify(stored or _DUMMY, password or "") and stored is not None
    except (VerificationError, InvalidHashError):
        return False


def _token_key(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


# --- limit prób ----------------------------------------------------------------------


def record_attempt(db: PanelDB, login: str, ip: str | None, ok: bool, now: datetime) -> None:
    db.execute("INSERT INTO attempts (ts, login, ip, ok) VALUES (?, ?, ?, ?)", (iso(now), login, ip, int(ok)))
    if ok:  # udane logowanie zeruje licznik dla tego loginu
        db.execute("DELETE FROM attempts WHERE login = ? AND ok = 0", (login,))
    db.execute("DELETE FROM attempts WHERE ts < ?", (iso(now - timedelta(days=30)),))


def locked_minutes(db: PanelDB, login: str, ip: str | None, now: datetime) -> int:
    """Ile minut blokady zostało (0 = można próbować). Liczy nieudane próby na login i na adres."""
    since = iso(now - FAILURE_WINDOW)
    worst = 0
    for column, value in (("login", login), ("ip", ip)):
        if not value:
            continue
        rows = db.execute(
            f"SELECT COUNT(*), MAX(ts) FROM attempts WHERE {column} = ? AND ok = 0 AND ts >= ?", (value, since)
        )
        count, last = rows[0]
        if count >= MAX_FAILURES and last:
            until = datetime.fromisoformat(last) + FAILURE_WINDOW
            worst = max(worst, int((until - now).total_seconds() // 60) + 1)
    return worst


def unlock(db: PanelDB, login: str) -> int:
    return len(db.execute("DELETE FROM attempts WHERE login = ? AND ok = 0 RETURNING 1", (login,)))


# --- sesje ----------------------------------------------------------------------------


def create_session(db: PanelDB, login: str, ip: str | None, now: datetime) -> str:
    token = secrets.token_urlsafe(32)
    db.execute(
        "INSERT INTO sessions (token, login, csrf, created, seen, ip) VALUES (?, ?, ?, ?, ?, ?)",
        (_token_key(token), login, secrets.token_urlsafe(32), iso(now), iso(now), ip),
    )
    return token


def get_session(db: PanelDB, token: str | None, now: datetime, idle: timedelta) -> dict | None:
    if not token:
        return None
    key = _token_key(token)
    rows = db.execute("SELECT login, csrf, created, seen FROM sessions WHERE token = ?", (key,))
    if not rows:
        return None
    login, csrf, created, seen = rows[0]
    expired = now - datetime.fromisoformat(seen) > idle or now - datetime.fromisoformat(created) > SESSION_MAX_AGE
    if expired or db.admin_hash(login) is None:
        db.execute("DELETE FROM sessions WHERE token = ?", (key,))
        return None
    db.execute("UPDATE sessions SET seen = ? WHERE token = ?", (iso(now), key))
    return {"login": login, "csrf": csrf}


def delete_session(db: PanelDB, token: str | None) -> None:
    if token:
        db.execute("DELETE FROM sessions WHERE token = ?", (_token_key(token),))


def purge_sessions(db: PanelDB, now: datetime) -> None:
    db.execute("DELETE FROM sessions WHERE created < ?", (iso(now - SESSION_MAX_AGE),))


def same(a: str | None, b: str | None) -> bool:
    """Porównanie w stałym czasie; w bajtach, bo z tekstem spoza ASCII compare_digest kończy się wyjątkiem."""
    return bool(a) and bool(b) and secrets.compare_digest(str(a).encode(errors="replace"), str(b).encode(errors="replace"))
