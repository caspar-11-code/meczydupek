"""Lokalny stan bota w SQLite: ostatni odczyt, wysłane przypomnienia, urlopy, logi komend."""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from .model import Item

_SCHEMA = """
CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sent (key TEXT PRIMARY KEY, day TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS vacations (person TEXT NOT NULL, start TEXT NOT NULL, end TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS command_log (ts TEXT NOT NULL, person TEXT, discord_id TEXT, command TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS ai_questions (ts TEXT NOT NULL, person TEXT NOT NULL, question TEXT);
CREATE TABLE IF NOT EXISTS panel_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created TEXT NOT NULL,
    who TEXT NOT NULL,
    kind TEXT NOT NULL,
    args TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'pending',
    started TEXT,
    finished TEXT,
    result TEXT
);
"""
# panel_requests: prośby panelu administratora do bota (pending → running → done | error); wykonuje je bot.
PANEL_REQUEST_COLUMNS = ("id", "created", "who", "kind", "args", "status", "started", "finished", "result")


class Store:
    def __init__(self, path: Path | str):
        self._lock = threading.RLock()
        # timeout: z bazy korzysta też panel administratora (osobny proces) – krótkie transakcje, czekamy na blokadę.
        self._db = sqlite3.connect(str(path), check_same_thread=False, timeout=15)
        with self._lock, self._db:
            self._db.executescript(_SCHEMA)

    def close(self) -> None:
        with self._lock:
            self._db.close()

    def _execute(self, sql: str, args: tuple = ()) -> list[tuple]:
        with self._lock, self._db:
            return self._db.execute(sql, args).fetchall()

    # --- klucz/wartość ----------------------------------------------------

    def get(self, key: str, default: str | None = None) -> str | None:
        rows = self._execute("SELECT value FROM kv WHERE key = ?", (key,))
        return rows[0][0] if rows else default

    def set(self, key: str, value: str) -> None:
        self._execute(
            "INSERT INTO kv (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )

    def get_json(self, key: str, default: Any = None) -> Any:
        value = self.get(key)
        return default if value is None else json.loads(value)

    def set_json(self, key: str, value: Any) -> None:
        self.set(key, json.dumps(value, ensure_ascii=False))

    # --- migawki elementów -------------------------------------------------

    def save_items(self, slot: str, items: dict[str, Item]) -> None:
        self.set_json(f"items:{slot}", [item.to_dict() for item in items.values()])

    def load_items(self, slot: str) -> dict[str, Item] | None:
        data = self.get_json(f"items:{slot}")
        if data is None:
            return None
        return {entry["key"]: Item.from_dict(entry) for entry in data}

    # --- wysłane (deduplikacja) -------------------------------------------

    def was_sent(self, key: str) -> bool:
        return bool(self._execute("SELECT 1 FROM sent WHERE key = ?", (key,)))

    def mark_sent(self, key: str, day: date) -> None:
        self._execute("INSERT OR IGNORE INTO sent (key, day) VALUES (?, ?)", (key, day.isoformat()))

    # --- urlopy -------------------------------------------------------------

    def add_vacation(self, person: str, start: date, end: date) -> None:
        self._execute(
            "INSERT INTO vacations (person, start, end) VALUES (?, ?, ?)",
            (person, start.isoformat(), end.isoformat()),
        )

    def on_vacation(self, person: str, day: date) -> bool:
        return bool(
            self._execute(
                "SELECT 1 FROM vacations WHERE person = ? AND start <= ? AND end >= ?",
                (person, day.isoformat(), day.isoformat()),
            )
        )

    # --- logi i AI ----------------------------------------------------------

    def log_command(self, person: str | None, discord_id: int | None, command: str, when: datetime) -> None:
        self._execute(
            "INSERT INTO command_log (ts, person, discord_id, command) VALUES (?, ?, ?, ?)",
            (when.isoformat(timespec="seconds"), person, str(discord_id or ""), command),
        )

    def add_ai_question(self, person: str, question: str, when: datetime) -> None:
        self._execute(
            "INSERT INTO ai_questions (ts, person, question) VALUES (?, ?, ?)",
            (when.isoformat(timespec="seconds"), person, question),
        )

    def ai_questions_on(self, person: str, day: date) -> int:
        rows = self._execute(
            "SELECT COUNT(*) FROM ai_questions WHERE person = ? AND substr(ts, 1, 10) = ?",
            (person, day.isoformat()),
        )
        return rows[0][0]

    def purge(self, today: date, keep_questions_days: int) -> None:
        limit = (today - timedelta(days=keep_questions_days)).isoformat()
        self._execute("UPDATE ai_questions SET question = NULL WHERE substr(ts, 1, 10) < ?", (limit,))
        old = (today - timedelta(days=400)).isoformat()
        self._execute("DELETE FROM sent WHERE day < ?", (old,))
        commands = (today - timedelta(days=180)).isoformat()  # kto i kiedy użył komendy – najwyżej pół roku
        self._execute("DELETE FROM command_log WHERE substr(ts, 1, 10) < ?", (commands,))
        requests = (today - timedelta(days=90)).isoformat()
        self._execute("DELETE FROM panel_requests WHERE substr(created, 1, 10) < ?", (requests,))

    # --- prośby panelu administratora ------------------------------------------

    def add_panel_request(self, kind: str, args: dict | None, who: str, when: datetime) -> int:
        with self._lock, self._db:
            cursor = self._db.execute(
                "INSERT INTO panel_requests (created, who, kind, args) VALUES (?, ?, ?, ?)",
                (when.isoformat(timespec="seconds"), who, kind, json.dumps(args or {}, ensure_ascii=False)),
            )
            return int(cursor.lastrowid)

    @staticmethod
    def _request(row: tuple | None) -> dict | None:
        if row is None:
            return None
        request = dict(zip(PANEL_REQUEST_COLUMNS, row, strict=True))
        request["args"] = json.loads(request["args"] or "{}")
        request["result"] = json.loads(request["result"]) if request["result"] else None
        return request

    def claim_panel_request(self, when: datetime) -> dict | None:
        """Najstarsza czekająca prośba, oznaczona jako wykonywana (wykonuje tylko bot – jeden odbiorca)."""
        columns = ", ".join(PANEL_REQUEST_COLUMNS)
        with self._lock, self._db:
            row = self._db.execute(
                f"SELECT {columns} FROM panel_requests WHERE status = 'pending' ORDER BY id LIMIT 1"
            ).fetchone()
            if row is None:
                return None
            self._db.execute(
                "UPDATE panel_requests SET status = 'running', started = ? WHERE id = ?",
                (when.isoformat(timespec="seconds"), row[0]),
            )
        request = self._request(row)
        request["status"] = "running"
        return request

    def finish_panel_request(self, request_id: int, status: str, result: Any, when: datetime) -> None:
        self._execute(
            "UPDATE panel_requests SET status = ?, finished = ?, result = ? WHERE id = ?",
            (status, when.isoformat(timespec="seconds"), json.dumps(result, ensure_ascii=False), request_id),
        )

    def interrupt_panel_requests(self, when: datetime) -> int:
        """Po restarcie bota: prośby przerwane w trakcie → błąd (panel może poprosić jeszcze raz)."""
        with self._lock, self._db:
            cursor = self._db.execute(
                "UPDATE panel_requests SET status = 'error', finished = ?, result = ? WHERE status = 'running'",
                (when.isoformat(timespec="seconds"), json.dumps({"text": "Przerwane restartem bota."}, ensure_ascii=False)),
            )
            return cursor.rowcount

    def panel_request(self, request_id: int) -> dict | None:
        columns = ", ".join(PANEL_REQUEST_COLUMNS)
        rows = self._execute(f"SELECT {columns} FROM panel_requests WHERE id = ?", (request_id,))
        return self._request(rows[0] if rows else None)

    def panel_requests(self, limit: int = 20, kind: str | None = None) -> list[dict]:
        columns = ", ".join(PANEL_REQUEST_COLUMNS)
        if kind:
            rows = self._execute(
                f"SELECT {columns} FROM panel_requests WHERE kind = ? ORDER BY id DESC LIMIT ?", (kind, limit)
            )
        else:
            rows = self._execute(f"SELECT {columns} FROM panel_requests ORDER BY id DESC LIMIT ?", (limit,))
        return [self._request(row) for row in rows]

    def clone_in_memory(self) -> "Store":
        """Kopia do podglądu wiadomości – zmiany w niej nie dotykają prawdziwego stanu."""
        copy = Store(":memory:")
        with self._lock:
            self._db.backup(copy._db)
        return copy

    def backup(self, target: Path) -> None:
        with self._lock:
            destination = sqlite3.connect(str(target))
            try:
                self._db.backup(destination)
            finally:
                destination.close()
