"""Baza panelu (data/panel.db): konta administratorów, sesje, próby logowania, dziennik, wersje config.

Pisze do niej tylko panel. Hasła tylko jako skrót argon2; sesje jako skrót losowego tokenu z ciasteczka.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

_SCHEMA = """
CREATE TABLE IF NOT EXISTS admins (
    login TEXT PRIMARY KEY, hash TEXT NOT NULL, created TEXT NOT NULL, changed TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    token TEXT PRIMARY KEY, login TEXT NOT NULL, csrf TEXT NOT NULL,
    created TEXT NOT NULL, seen TEXT NOT NULL, ip TEXT
);
CREATE TABLE IF NOT EXISTS attempts (ts TEXT NOT NULL, login TEXT NOT NULL, ip TEXT, ok INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS audit (
    id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, login TEXT, ip TEXT, action TEXT NOT NULL, details TEXT
);
CREATE TABLE IF NOT EXISTS versions (
    id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, login TEXT, ip TEXT, note TEXT,
    digest TEXT NOT NULL, content TEXT NOT NULL
);
"""


def iso(when: datetime) -> str:
    return when.isoformat(timespec="seconds")


class PanelDB:
    def __init__(self, path: Path | str):
        self._lock = threading.RLock()
        self._db = sqlite3.connect(str(path), check_same_thread=False, timeout=15)
        with self._lock, self._db:
            self._db.executescript(_SCHEMA)

    def close(self) -> None:
        with self._lock:
            self._db.close()

    def execute(self, sql: str, args: tuple = ()) -> list[tuple]:
        with self._lock, self._db:
            return self._db.execute(sql, args).fetchall()

    def insert(self, sql: str, args: tuple = ()) -> int:
        with self._lock, self._db:
            return int(self._db.execute(sql, args).lastrowid)

    # --- konta ------------------------------------------------------------------

    def admin_hash(self, login: str) -> str | None:
        rows = self.execute("SELECT hash FROM admins WHERE login = ?", (login,))
        return rows[0][0] if rows else None

    def set_admin(self, login: str, password_hash: str, when: datetime) -> None:
        self.execute(
            "INSERT INTO admins (login, hash, created, changed) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(login) DO UPDATE SET hash = excluded.hash, changed = excluded.changed",
            (login, password_hash, iso(when), iso(when)),
        )

    def remove_admin(self, login: str) -> bool:
        with self._lock, self._db:
            removed = self._db.execute("DELETE FROM admins WHERE login = ?", (login,)).rowcount
            self._db.execute("DELETE FROM sessions WHERE login = ?", (login,))
        return bool(removed)

    def admins(self) -> list[tuple[str, str, str]]:
        return self.execute("SELECT login, created, changed FROM admins ORDER BY login")

    # --- dziennik ------------------------------------------------------------------

    def log(self, when: datetime, login: str | None, ip: str | None, action: str, details: Any = None) -> int:
        return self.insert(
            "INSERT INTO audit (ts, login, ip, action, details) VALUES (?, ?, ?, ?, ?)",
            (iso(when), login, ip, action, json.dumps(details, ensure_ascii=False) if details is not None else None),
        )

    @staticmethod
    def _entry(r: tuple) -> dict:
        return {"id": r[0], "ts": r[1], "login": r[2], "ip": r[3], "action": r[4], "details": json.loads(r[5]) if r[5] else None}

    def audit(self, limit: int = 100) -> list[dict]:
        rows = self.execute("SELECT id, ts, login, ip, action, details FROM audit ORDER BY id DESC LIMIT ?", (limit,))
        return [self._entry(r) for r in rows]

    def audit_entry(self, entry_id: int) -> dict | None:
        rows = self.execute("SELECT id, ts, login, ip, action, details FROM audit WHERE id = ?", (entry_id,))
        return self._entry(rows[0]) if rows else None

    # --- wersje config ---------------------------------------------------------------

    def add_version(self, when: datetime, login: str | None, ip: str | None, note: str, digest: str, content: str) -> int:
        return self.insert(
            "INSERT INTO versions (ts, login, ip, note, digest, content) VALUES (?, ?, ?, ?, ?, ?)",
            (iso(when), login, ip, note, digest, content),
        )

    def has_version(self, digest: str) -> bool:
        return bool(self.execute("SELECT 1 FROM versions WHERE digest = ? LIMIT 1", (digest,)))

    def versions(self, limit: int = 50) -> list[dict]:
        rows = self.execute("SELECT id, ts, login, note, digest FROM versions ORDER BY id DESC LIMIT ?", (limit,))
        return [{"id": r[0], "ts": r[1], "login": r[2], "note": r[3], "digest": r[4]} for r in rows]

    def version(self, version_id: int) -> dict | None:
        rows = self.execute("SELECT id, ts, login, note, digest, content FROM versions WHERE id = ?", (version_id,))
        if not rows:
            return None
        r = rows[0]
        return {"id": r[0], "ts": r[1], "login": r[2], "note": r[3], "digest": r[4], "content": r[5]}

    def previous_version(self, version_id: int) -> dict | None:
        rows = self.execute("SELECT id FROM versions WHERE id < ? ORDER BY id DESC LIMIT 1", (version_id,))
        return self.version(rows[0][0]) if rows else None
