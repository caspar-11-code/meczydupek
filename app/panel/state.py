"""Warstwa danych panelu: config, stan bota, kolejka próśb, baza wiedzy, Ollama, wersje i dziennik."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import httpx

from ..ai.documents import APPROVED_KEY, INDEXED_KEY, REINDEX_ERROR_KEY, file_stamp, list_documents, relative_name
from ..bridge import REQUEST_KINDS, STATUS_KEY
from ..calendar_pl import WorkCalendar
from ..config import ROOT, Config
from ..model import Item
from ..plan import Plan
from ..store import Store
from .configfile import ConfigFile, Conflict, SaveError, diff
from .docfiles import writable
from .db import PanelDB
from .settings import PanelSettings

BOT_STALE = timedelta(minutes=3)  # bot zapisuje stan co 30 s
REINDEX_KEY = "ai_last_reindex"
# Kolejność na ekranie Baza wiedzy: najpierw pliki, z którymi trzeba coś zrobić.
DOC_STATES = ("new", "changed", "waiting", "unreadable", "empty", "indexed", "skipped")


@dataclass
class Saved:
    changed: bool
    digest: str
    diff: str


def document_state(stamp: dict, entry: dict | None) -> tuple[str, int | None]:
    """Stan zatwierdzonego pliku względem ostatniej przebudowy indeksu i liczba jego fragmentów."""
    if entry is None:
        return "waiting", None
    # Dysk Windows w kontenerze zaokrągla czas zapisu, więc drobna różnica to dalej ten sam plik.
    if entry["size"] != stamp["size"] or abs(entry["mtime"] - stamp["mtime"]) > 2e9:
        return "changed", None
    if entry["fragments"] is None:
        return "unreadable", None
    return ("indexed" if entry["fragments"] else "empty"), entry["fragments"]


class PanelState:
    def __init__(self, settings: PanelSettings):
        self.settings = settings
        settings.data.mkdir(parents=True, exist_ok=True)
        self.db = PanelDB(settings.panel_db)
        self.config_file = ConfigFile(settings.config_file)
        self._calendars: dict[str, WorkCalendar] = {}
        self._bot_store: Store | None = None
        self._plan: tuple[tuple, Plan] | None = None

    def calendar(self, cfg: Config) -> WorkCalendar:
        """Dni robocze wg schedule.holidays_country (jak w bocie)."""
        country = cfg.schedule.holidays_country.upper()
        if country not in self._calendars:
            self._calendars[country] = WorkCalendar(country)
        return self._calendars[country]

    def now(self) -> datetime:
        return self.settings.clock()

    @property
    def bot_store(self) -> Store:
        if self._bot_store is None:
            self._bot_store = Store(self.settings.bot_db)
        return self._bot_store

    # --- config ---------------------------------------------------------------------

    def config(self) -> tuple[Config | None, str | None, str, str]:
        return self.config_file.load()

    def save_config(
        self, changes: list, *, login: str, ip: str | None, note: str, expected: str | None
    ) -> Saved:
        """Zmiana ustawień: sprawdzenie wersji pliku, walidacja jak w bocie, zapis atomowy, wersja, dziennik."""
        text, current = self.config_file.read()
        if expected and expected != current:
            raise Conflict("Plik config.yaml zmienił się w międzyczasie – odśwież stronę i wprowadź zmianę jeszcze raz.")
        self.config_file.check_content(changes)
        new_text = self.config_file.render(text, changes)
        return self._write(text, current, new_text, login=login, ip=ip, note=note, action="config_save")

    def restore_version(self, version_id: int, *, login: str, ip: str | None) -> Saved:
        version = self.db.version(version_id)
        if version is None:
            raise SaveError("Nie ma takiej wersji.")
        text, current = self.config_file.read()
        return self._write(
            text, current, version["content"], login=login, ip=ip,
            note=f"przywrócenie wersji #{version_id}", action="config_restore",
        )

    def _write(self, text: str, current: str, new_text: str, *, login: str, ip: str | None, note: str, action: str) -> Saved:
        self.config_file.validate(new_text)
        if new_text == text:
            return Saved(False, current, "")
        now = self.now()
        if not self.db.has_version(current):
            self.db.add_version(now, None, None, "stan zastany (przed zmianą z panelu)", current, text)
        new_digest = self.config_file.write_atomic(new_text)
        changes = diff(text, new_text)
        self.db.add_version(now, login, ip, note, new_digest, new_text)
        self.db.log(now, login, ip, action, {"note": note, "diff": changes[:20000]})
        return Saved(True, new_digest, changes)

    # --- zadania (dane Jiry, które bot już ma – tylko odczyt) ------------------------------

    def plan(self) -> Plan:
        """Plan jak w bocie (data/plan_seed.json, inaczej kopia w obrazie) – do liderów i odpowiedzialnych.

        Plik pusty albo uszkodzony jest pomijany: brak planu nie może wyłączyć ekranów panelu."""
        for path in (self.settings.data / "plan_seed.json", ROOT / "data" / "plan_seed.json"):
            try:
                stamp = (str(path), path.stat().st_mtime_ns)
                if self._plan is None or self._plan[0] != stamp:
                    self._plan = (stamp, Plan.load(path))
                return self._plan[1]
            except (OSError, ValueError, LookupError, AttributeError, TypeError):
                continue
        return Plan({})

    def items(self) -> dict[str, Item]:
        try:
            return self.bot_store.load_items("last") or {}
        except sqlite3.Error:
            return {}

    def items_synced(self) -> str | None:
        try:
            return self.bot_store.get("last_sync")
        except sqlite3.Error:
            return None

    # --- stan bota i kolejka ------------------------------------------------------------

    def bot_status(self) -> dict | None:
        try:
            return self.bot_store.get_json(STATUS_KEY)
        except sqlite3.Error:
            return None

    def bot_alive(self, status: dict | None) -> bool:
        if not status or not status.get("updated"):
            return False
        updated = datetime.fromisoformat(status["updated"])
        if updated.tzinfo is None:
            updated = updated.replace(tzinfo=self.now().tzinfo)
        return self.now() - updated < BOT_STALE

    def ask_bot(self, kind: str, args: dict | None, *, login: str, ip: str | None) -> int:
        if kind not in REQUEST_KINDS:
            raise ValueError(kind)
        request_id = self.bot_store.add_panel_request(kind, args, login, self.now())
        self.db.log(self.now(), login, ip, "request", {"kind": kind, "args": args or {}, "id": request_id})
        return request_id

    def request(self, request_id: int) -> dict | None:
        return self.bot_store.panel_request(request_id)

    def requests(self, limit: int = 10, kind: str | None = None) -> list[dict]:
        return self.bot_store.panel_requests(limit, kind)

    def last_result(self, kind: str) -> dict | None:
        done = [r for r in self.requests(10, kind) if r["status"] in ("done", "error")]
        return done[0] if done else None

    # --- baza wiedzy ----------------------------------------------------------------------

    def docs_root(self, cfg: Config) -> Path:
        return self.settings.docs_path or Path(cfg.ai.docs_path)

    def documents(self, cfg: Config) -> dict:
        root = self.docs_root(cfg)
        included, skipped = list_documents(root, cfg.ai.exclude_name_patterns)
        approved = set(self.bot_store.get_json(APPROVED_KEY, []) or [])
        fragments = self.index_counts()
        indexed = self.bot_store.get_json(INDEXED_KEY)
        built = self.bot_store.get(REINDEX_KEY)
        files = []
        for path, why in [*((p, None) for p in included), *skipped]:
            name = relative_name(path, root)
            try:
                stamp = file_stamp(path)
            except OSError:  # usunięty między odczytem listy a tą chwilą
                continue
            if why:
                state, count = "skipped", None
            elif name not in approved:
                state, count = "new", None
            elif indexed is None:  # indeks zbudował bot sprzed 0.7.0: wiadomo tylko, które pliki w nim są
                count = (fragments or {}).get(name)
                newer = built is not None and stamp["mtime"] / 1e9 > datetime.fromisoformat(built).timestamp()
                state = "waiting" if not count else "changed" if newer else "indexed"
            else:
                state, count = document_state(stamp, indexed.get(name))
            files.append({
                "name": name, "size": stamp["size"], "state": state, "fragments": count, "why": why,
                "modified": datetime.fromtimestamp(stamp["mtime"] / 1e9, self.now().tzinfo),
            })
        files.sort(key=lambda f: (DOC_STATES.index(f["state"]), f["name"].casefold()))
        return {
            "root": str(root),
            "exists": root.is_dir(),
            "writable": writable(root),
            "files": files,
            "new": [f["name"] for f in files if f["state"] == "new"],
            "fragments": None if fragments is None else sum(fragments.values()),
            "last_reindex": built,
            "error": self.bot_store.get(REINDEX_ERROR_KEY),
        }

    def index_counts(self) -> dict[str, int] | None:
        """Liczba fragmentów z każdego źródła w indeksie bota (zadania z Jiry i pliki); None = indeksu nie ma."""
        path = self.settings.index_db
        if not path.exists():
            return None
        try:
            with closing(sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True, timeout=5)) as db:
                return dict(db.execute("SELECT ref, COUNT(*) FROM chunks GROUP BY ref").fetchall())
        except sqlite3.Error:
            return None

    # --- Ollama (bez sekretów; tylko odczyt listy modeli) ---------------------------------------

    @staticmethod
    def ollama(cfg: Config, transport: httpx.BaseTransport | None = None) -> dict:
        result: dict[str, Any] = {"available": False, "models": [], "loaded": []}
        try:
            with httpx.Client(base_url=cfg.ai.ollama_url.rstrip("/"), timeout=2.0, trust_env=False, transport=transport) as http:
                tags = http.get("/api/tags")
                tags.raise_for_status()
                result["models"] = sorted(m.get("name", "") for m in tags.json().get("models", []))
                ps = http.get("/api/ps")
                ps.raise_for_status()
                result["loaded"] = sorted(m.get("name", "") for m in ps.json().get("models", []))
                result["available"] = True
        except (httpx.HTTPError, ValueError):
            pass
        return result
