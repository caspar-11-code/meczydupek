"""Most bot ↔ panel administratora: przeładowanie config bez restartu, rekord stanu i kolejka próśb panelu.

Panel nie ma tokenów ani połączenia z Discordem. Prosi bota przez tabelę `panel_requests` w bazie bota,
a bot co kilka sekund wykonuje prośby i zapisuje wynik (te same funkcje co komendy /mdk-*). Stan bota dla
ekranu Przegląd bot zapisuje co 30 s w kv „panel_status”. Bez nowego kanału sieciowego.
"""

from __future__ import annotations

import asyncio
import copy
import hashlib
import logging
from contextlib import nullcontext
from datetime import datetime
from pathlib import Path
from typing import Any

from . import __version__
from .actions import ActionError, Actor
from .ai.documents import REINDEX_ERROR_KEY, forget_documents
from .config import ICONS, Config, ConfigError, parse_config
from .discovery import Schema, discover
from .i18n import set_language, tr
from .jira_client import JiraAuthError, JiraError
from .messages import fmt_date
from .scheduler import Jobs, schedule_jobs
from .service import sanitize

log = logging.getLogger(__name__)

STATUS_KEY = "panel_status"
REQUEST_KINDS = ("sync", "preview", "reindex", "forget", "mode", "check_people", "jira_test", "task", "avatar")
AVATARS = Path(__file__).parent / "panel" / "static"  # awatar-<wariant>.png, wszystkie w obrazie bota
# Zmiany zadań z panelu – te same funkcje co komendy Discorda (/zrobione, /wtoku, /blokada, /odblokuj, /nieaktualne,
# /przesun, /akceptuj) oraz odrzucenie propozycji (tylko w panelu: zamknięcie z etykietą „odrzucone”). Z panelu nic się w Jirze
# nie usuwa.
TASK_ACTIONS = ("done", "in_progress", "blocked", "unblock", "obsolete", "move", "accept", "reject")

# Te ustawienia działają dopiero po restarcie bota (połączenia i wykrywanie schematu Jiry robione przy starcie).
RESTART_KEYS: tuple[tuple[str, ...], ...] = (
    ("timezone",),
    ("jira", "site"), ("jira", "cloud_id"), ("jira", "api_base"), ("jira", "project_key"),
    ("jira", "custom_names"), ("jira", "ids"),
    ("discord", "guild_id"),
    ("ai", "enabled"), ("ai", "ollama_url"), ("ai", "embed_model"), ("ai", "docs_path"),
    ("language",),  # nazwy i opisy komend na Discordzie rejestrowane przy starcie
)


def _get(cfg: Any, path: tuple[str, ...]) -> Any:
    for part in path:
        cfg = getattr(cfg, part)
    return cfg


def _set(cfg: Any, path: tuple[str, ...], value: Any) -> None:
    for part in path[:-1]:
        cfg = getattr(cfg, part)
    setattr(cfg, path[-1], value)


def restart_changes(running: Config, new: Config) -> list[str]:
    return [".".join(path) for path in RESTART_KEYS if _get(running, path) != _get(new, path)]


def merge_for_reload(running: Config, new: Config) -> tuple[Config, list[str]]:
    """Nowa konfiguracja do przyjęcia od razu: ustawienia „po restarcie” zostają z działającej wersji."""
    pending = restart_changes(running, new)
    merged = new.model_copy(deep=True)
    for path in RESTART_KEYS:
        _set(merged, path, copy.deepcopy(_get(running, path)))
    return merged, pending


def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


class ConfigWatcher:
    """Pilnuje pliku config.yaml: nowa poprawna wersja → Config, błędna → błąd i bot zostaje przy starej."""

    def __init__(self, path: Path):
        self.path = path
        self.digest: str | None = None
        self.error: str | None = None
        self.error_at: str | None = None
        self.loaded_at: str | None = None

    def load(self) -> Config:
        """Pierwsze wczytanie przy starcie bota."""
        if not self.path.exists():
            raise ConfigError(tr("Brak pliku konfiguracji: {path} (wzór: config/config.example.yaml)").format(path=self.path))
        raw = self.path.read_bytes()
        cfg = parse_config(raw, str(self.path))
        self.digest = digest(raw)
        self.loaded_at = datetime.now().isoformat(timespec="seconds")
        return cfg

    def poll(self, now: datetime) -> Config | None:
        """None = bez zmian albo błąd (opis w self.error)."""
        try:
            raw = self.path.read_bytes()
        except OSError as exc:
            self._fail(tr("Nie mogę odczytać {name}: {error}").format(name=self.path.name, error=type(exc).__name__), now)
            return None
        current = digest(raw)
        if current == self.digest:
            self.error = self.error_at = None  # np. plik przywrócony do działającej wersji
            return None
        try:
            cfg = parse_config(raw, self.path.name)
        except ConfigError as exc:
            self._fail(str(exc), now)
            return None
        self.digest = current
        self.error = self.error_at = None
        self.loaded_at = now.isoformat(timespec="seconds")
        return cfg

    def _fail(self, text: str, now: datetime) -> None:
        if self.error != text:
            log.error("Nowa konfiguracja odrzucona – bot zostaje przy poprzedniej: %s", text)
            self.error_at = now.isoformat(timespec="seconds")
        self.error = text


def schema_summary(schema: Schema | None) -> dict | None:
    if schema is None:
        return None
    return {
        "project_key": schema.project_key,
        "project_id": schema.project_id,
        "types": dict(schema.types),
        "statuses": dict(schema.statuses),
        "fields": {"start": schema.field_start, "support": schema.field_support},
        "links": {"blocks": schema.link_blocks, "relates": schema.link_relates},
    }


class PanelBridge:
    def __init__(
        self,
        bot: Any,
        jobs: Jobs,
        scheduler: Any,
        watcher: ConfigWatcher,
        *,
        secrets: dict[str, bool] | None = None,
    ):
        self.bot = bot
        self.service = bot.service
        self.jobs = jobs
        self.scheduler = scheduler
        self.watcher = watcher
        self.secrets = secrets or {}
        self.pending_restart: list[str] = []
        self.started = self.service.now().isoformat(timespec="seconds")
        self._ai_loaded: bool | None = None
        self._noted_error: str | None = None

    def install(self) -> None:
        interrupted = self.service.store.interrupt_panel_requests(self.service.now())
        if interrupted:
            log.warning("Prośby panelu przerwane restartem: %d", interrupted)
        self.scheduler.add_job(self.process, "interval", seconds=5, id="panel_requests")
        self.scheduler.add_job(self.reload, "interval", seconds=30, id="config_watch")
        self.scheduler.add_job(self.refresh_status, "interval", seconds=30, id="panel_status")
        self.write_status()

    # --- przeładowanie config --------------------------------------------------------

    async def reload(self) -> bool:
        now = self.service.now()
        # Bez wątku: walidacja config ustawia język (Config._prepare), więc od razu wracamy do języka działającego
        # bota, zanim jakakolwiek inna korutyna coś wyśle. Zmiana języka działa dopiero po restarcie (RESTART_KEYS).
        new = self.watcher.poll(now)
        set_language(self.service.cfg.language)
        if new is None:
            if self.watcher.error and self.watcher.error != self._noted_error:
                self.bot.note_error(tr("config.yaml: błąd – działa poprzednia wersja (szczegóły w panelu)"))
            self._noted_error = self.watcher.error
            self.write_status()
            return False
        merged, pending = merge_for_reload(self.service.cfg, new)
        async with self.bot.write_lock:
            self.service.apply_config(merged)
            assistant = self.bot.assistant
            if assistant is not None:
                assistant.cfg = merged.ai
                if hasattr(assistant.llm, "keep_alive"):
                    assistant.llm.keep_alive = merged.ai.keep_alive
            schedule_jobs(self.scheduler, self.jobs)
        self.pending_restart = pending
        log.info("Konfiguracja przeładowana bez restartu%s", f" (po restarcie: {', '.join(pending)})" if pending else "")
        self.write_status()
        return True

    # --- rekord stanu ------------------------------------------------------------------

    async def refresh_status(self) -> None:
        assistant = self.bot.assistant
        if assistant is not None and hasattr(assistant.llm, "is_loaded"):
            self._ai_loaded = await asyncio.to_thread(assistant.llm.is_loaded, assistant.cfg.llm_model)
        self.write_status()

    def status(self) -> dict:
        service = self.service
        store = service.store
        planned = service.live_planned()
        assistant = self.bot.assistant
        fragments = None
        if assistant is not None:
            try:
                fragments = assistant.index.count()
            except Exception:  # stan to dodatek – nie może zatrzymać bota
                fragments = None
        return {
            "version": __version__,
            "updated": service.now().isoformat(timespec="seconds"),
            "started": self.started,
            "mode": service.mode,
            "mode_source": "baza" if store.get("mode") else "config",
            "language": service.cfg.language,
            "live_planned": planned.isoformat(timespec="minutes") if planned else None,
            "last_sync": store.get("last_sync"),
            "items": len(service.items),
            "secrets": self.secrets,
            "errors": list(getattr(self.bot, "recent_errors", [])),
            "ai": {"enabled": assistant is not None, "loaded": self._ai_loaded, "fragments": fragments},
            "schema": schema_summary(service.schema),
            "config": {
                "loaded_at": self.watcher.loaded_at,
                "digest": self.watcher.digest,
                "error": self.watcher.error,
                "error_at": self.watcher.error_at,
                "restart_pending": self.pending_restart,
            },
        }

    def write_status(self) -> None:
        try:
            self.service.store.set_json(STATUS_KEY, self.status())
        except Exception:
            log.exception("Nie udało się zapisać stanu dla panelu")

    # --- kolejka próśb panelu ------------------------------------------------------------

    async def process(self, limit: int = 5) -> int:
        store = self.service.store
        done = 0
        for _ in range(limit):
            request = store.claim_panel_request(self.service.now())
            if request is None:
                break
            await self.reload()  # prośba wysłana zaraz po zapisie ustawień działa już według nich
            try:
                result, status = await self.handle(request["kind"], request["args"], request.get("who")), "done"
            except Exception as exc:
                result, status = {"text": await self.describe_error(exc, request["kind"])}, "error"
            store.finish_panel_request(request["id"], status, result, self.service.now())
            log.info("Prośba panelu %s (%s, %s): %s", request["id"], request["kind"], request["who"], status)
            done += 1
        if done:
            self.write_status()
        return done

    async def describe_error(self, exc: Exception, kind: str) -> str:
        if isinstance(exc, ValueError):
            return str(exc)
        if isinstance(exc, JiraAuthError):
            self.bot.note_error(tr("Jira: odrzucony token"))
            await self.bot.alert_auth()
            return tr("Jira odrzuciła połączenie (token). Koordynacja dostała informację.")
        if isinstance(exc, JiraError):
            self.bot.note_error(f"panel {kind}: {exc}")
            return tr("Jira nie odpowiada: {error}").format(error=exc)
        if isinstance(exc, RuntimeError):
            return tr("Bot jeszcze łączy się z Jirą – spróbuj za chwilę.")
        log.exception("Prośba panelu %s nieudana", kind)
        self.bot.note_error(f"panel {kind}: {type(exc).__name__}")
        return tr("Coś poszło nie tak – szczegóły w logach bota.")

    async def handle(self, kind: str, args: dict, who: str | None = None) -> dict:
        bot = self.bot
        service = self.service
        if kind == "sync":
            async with bot.write_lock:
                return {"text": await asyncio.to_thread(bot.sync_text)}
        if kind == "preview":
            days = max(1, min(31, int(args.get("days", 7))))
            return await asyncio.to_thread(self.preview, days)
        if kind == "reindex":
            text = await asyncio.to_thread(bot.reindex_text, bool(args.get("approve")), args.get("names"))
            if bot.assistant is None or service.store.get(REINDEX_ERROR_KEY):
                raise ValueError(text)  # w panelu „błąd”, nie „gotowe”
            return {"text": text}
        if kind == "forget":
            return {"text": await asyncio.to_thread(self.forget, [str(n) for n in args.get("names") or []])}
        if kind == "mode":
            mode = args.get("mode")
            if mode not in ("shadow", "live"):
                raise ValueError(tr("Tryb: shadow albo live."))
            async with bot.write_lock:
                result = await asyncio.to_thread(bot.switch_mode, mode)
            sent = 0
            for out in result.notify:
                sent += bool(await bot.dispatch_outgoing(out))
            return {"text": result.reply, "sent": sent}
        if kind == "check_people":
            return await self.check_people()
        if kind == "jira_test":
            return await asyncio.to_thread(self.jira_test)
        if kind == "task":
            return await self.task_action(args, who or "panel")
        if kind == "avatar":
            return await self.set_avatar(str(args.get("icon") or service.cfg.icon))
        raise ValueError(tr("Nieznana prośba panelu: {kind}").format(kind=kind))

    def forget(self, names: list[str]) -> str:
        """Pliki usunięte w panelu: bot od razu przestaje z nich korzystać, także gdy AI jest teraz wyłączone."""
        assistant = self.bot.assistant
        with assistant.indexing if assistant is not None else nullcontext():
            count = forget_documents(self.service.store, self.jobs.data / "ai_index.db", names)
        return tr("Usunięte z bazy wiedzy: {names}. Fragmentów usuniętych z indeksu: {count}.").format(
            names=", ".join(names), count=count)

    async def set_avatar(self, name: str) -> dict:
        """Awatar bota na Discordzie = ikona z panelu. Obraz jest w plikach bota, więc z panelu nie przychodzi żaden plik."""
        if name not in ICONS:
            raise ValueError(tr("Nieznana ikona: {name}").format(name=name))
        image = await asyncio.to_thread((AVATARS / f"awatar-{name}.png").read_bytes)
        await self.bot.set_avatar(image)
        return {"text": tr("Awatar na Discordzie zmieniony."), "icon": name}

    async def task_action(self, args: dict, who: str) -> dict:
        """Zmiana zadania z panelu w imieniu koordynacji (jak komenda Discorda), z dopiskiem loginu w komentarzu Jiry."""
        action = args.get("action")
        if action not in TASK_ACTIONS:
            raise ValueError(tr("Nieznana akcja zadania: {action}").format(action=action))
        people = self.service.people
        actor = Actor(people.coordinator, via=who, label=people.public_name(people.coordinator))
        acts = self.bot.actions
        ref = str(args.get("ref") or "")
        text = lambda name: str(args.get(name) or "").strip()  # noqa: E731
        calls = {
            "done": lambda: acts.zrobione(actor, ref, text("comment") or None),
            "in_progress": lambda: acts.wtoku(actor, ref),
            "blocked": lambda: acts.blokada(actor, ref, text("reason")),
            "unblock": lambda: acts.odblokuj(actor, ref),
            "obsolete": lambda: acts.nieaktualne(actor, ref, text("reason")),
            "move": lambda: acts.przesun(actor, ref, text("month"), text("reason")),
            "accept": lambda: acts.akceptuj(actor, ref, text("person"), text("window") or None),
            "reject": lambda: acts.odrzuc(actor, ref, text("reason") or None),
        }
        try:
            async with self.bot.write_lock:
                result = await asyncio.to_thread(calls[action])
        except ActionError as exc:
            raise ValueError(str(exc)) from None
        sent = 0
        for out in result.notify:
            sent += bool(await self.bot.dispatch_outgoing(out))
        return {"text": sanitize(result.reply), "sent": sent, "action": action, "ref": ref}

    def preview(self, days: int) -> dict:
        """To samo co /mdk-podglad, dodatkowo z podziałem na dzień i odbiorcę (dzień tygodnia 0–6 i adresat
        CHANNEL tłumaczy panel w swoim języku; teksty wiadomości są w języku bota)."""
        batch = self.service.preview(self.service.today(), days)
        entries = [
            {
                "day": fmt_date(day),
                "weekday": day.weekday(),
                "to": out.to,
                "text": sanitize(out.text),
            }
            for day, out in batch
        ]
        return {"text": self.bot.preview_text(days), "days": days, "entries": entries}

    async def check_people(self) -> dict:
        service = self.service
        cfg = service.cfg
        jira_ok: set[str] | None = None
        jira_error = None
        if service.client is not None:
            try:
                users = await asyncio.to_thread(service.client.assignable_users, cfg.jira.project_key)
                jira_ok = {u.get("accountId") for u in users}
            except JiraError as exc:
                jira_error = str(exc)[:200]
        people = {}
        for name, person in cfg.people.items():
            if not person.jira_account_id:
                jira = "not_set"
            elif jira_ok is None:
                jira = "unknown"
            else:
                jira = "ok" if person.jira_account_id in jira_ok else "missing"
            people[name] = {"jira": jira, "discord": await self.bot.member_status(person.discord_id)}
        return {"people": people, "jira_error": jira_error, "checked": service.now().isoformat(timespec="seconds")}

    def jira_test(self) -> dict:
        service = self.service
        if service.client is None:
            raise RuntimeError("Brak połączenia z Jirą")
        account = service.client.myself().get("displayName", "")
        schema = discover(service.client, service.cfg)
        return {"ok": True, "account": account, "schema": schema_summary(schema)}
