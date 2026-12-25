"""Harmonogram (APScheduler) i zadania okresowe bota."""

from __future__ import annotations

import asyncio
import logging
import os
import threading
import time as time_module
from datetime import timedelta
from pathlib import Path

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from .config import parse_time, parse_weekly
from .jira_client import JiraAuthError, JiraError

log = logging.getLogger(__name__)

HEARTBEAT_STALE_SECONDS = 600


def heartbeat_path(data: Path) -> Path:
    return data / "heartbeat"


def beat(data: Path) -> None:
    heartbeat_path(data).write_text(str(int(time_module.time())), encoding="ascii")


def start_watchdog(data: Path) -> None:
    """Gdy pętla bota się zawiesi, kończymy proces – Docker uruchomi go ponownie."""

    def watch() -> None:
        while True:
            time_module.sleep(60)
            try:
                age = time_module.time() - heartbeat_path(data).stat().st_mtime
            except OSError:
                continue
            if age > HEARTBEAT_STALE_SECONDS:
                log.critical("Brak oznak życia od %.0f s – kończę proces", age)
                os._exit(1)

    threading.Thread(target=watch, name="watchdog", daemon=True).start()


class Jobs:
    def __init__(self, bot, data: Path):
        self.bot = bot
        self.service = bot.service
        self.data = data
        self.lock = asyncio.Lock()

    # Kolejność ma znaczenie przy nadrabianiu po restarcie. Dzień tygodnia sprawdza Service.
    def timetable(self) -> list[tuple[str, object]]:
        schedule = self.service.cfg.schedule
        table: list[tuple[str, object]] = [("changes", parse_time(schedule.plan_changes_report))]
        if schedule.weekly_overview:
            table.append(("overview", parse_weekly(schedule.weekly_overview)[1]))
        table += [("daily", schedule.daily_time), ("token", schedule.daily_time)]
        if schedule.brief_time:
            table.append(("brief", schedule.brief_time))
        table.append(("summary", parse_weekly(schedule.weekly_summary)[1]))
        return table

    def within_hours(self) -> bool:
        start, end = self.service.cfg.schedule.hours
        return start <= self.service.now().time() <= end

    async def sync(self) -> bool:
        try:
            async with self.bot.write_lock:
                await asyncio.to_thread(self.service.sync)
            return True
        except JiraAuthError:
            self.bot.note_error("Jira: odrzucony token")
            await self.bot.alert_auth()
        except JiraError as exc:
            log.warning("Odczyt Jiry nieudany: %s", exc)
            self.bot.note_error(str(exc))
        except Exception as exc:
            log.exception("Odczyt Jiry nieudany")
            self.bot.note_error(type(exc).__name__)
        return False

    async def run(self, name: str) -> None:
        today = self.service.today()
        if not self.within_hours() or not self.service.calendar.is_workday(today):
            return
        async with self.lock:
            await self.sync()  # przy błędzie pracujemy na ostatnim stanie
            build = {
                "changes": self.service.changes,
                "overview": self.service.overview,
                "daily": self.service.daily,
                "token": self.service.token_reminder,
                "brief": self.service.brief,
                "summary": self.service.summary,
            }[name]
            try:
                batch = await asyncio.to_thread(build, today)
                for out in batch:
                    await self.bot.dispatch_outgoing(out, today)
            except Exception as exc:
                log.exception("Zadanie %s nieudane", name)
                self.bot.note_error(f"{name}: {type(exc).__name__}")

    async def catch_up(self) -> None:
        """Po restarcie wysyła to, co powinno już dziś wyjść (deduplikacja w bazie)."""
        now = self.service.now().time()
        for name, when in self.timetable():
            if now >= when:
                await self.run(name)

    async def go_live(self) -> None:
        """Zaplanowane przejście na tryb live (live_from) – w godzinach pracy dnia roboczego."""
        today = self.service.today()
        if not self.service.live_pending() or not self.within_hours() or not self.service.calendar.is_workday(today):
            return
        async with self.lock:
            await self.sync()  # listy startowe z aktualnego stanu Jiry
            try:
                async with self.bot.write_lock:
                    batch = await asyncio.to_thread(self.service.planned_live)
                log.info("Zaplanowane przejście na tryb live, wiadomości: %d", len(batch))
                for out in batch:
                    await self.bot.dispatch_outgoing(out, today)
            except Exception as exc:
                log.exception("Zaplanowane przejście na tryb live nieudane")
                self.bot.note_error(f"live: {type(exc).__name__}")

    async def heartbeat(self) -> None:
        beat(self.data)

    async def backup(self) -> None:
        def work() -> None:
            folder = self.data / "backups"
            folder.mkdir(parents=True, exist_ok=True)
            today = self.service.today()
            self.service.store.backup(folder / f"meczydupek_{today.isoformat()}.db")
            limit = (today - timedelta(days=self.service.cfg.backup.keep_days)).isoformat()
            for old in folder.glob("meczydupek_*.db"):
                if old.stem.split("_", 1)[1] < limit:
                    old.unlink()
            self.service.store.purge(today, self.service.cfg.ai.keep_questions_days)

        try:
            await asyncio.to_thread(work)
        except Exception as exc:
            log.exception("Kopia zapasowa nieudana")
            self.bot.note_error(f"backup: {type(exc).__name__}")


TIMETABLE_JOBS = ("changes", "overview", "daily", "token", "brief", "summary")


def _replace(scheduler: AsyncIOScheduler, job_id: str, *args, **kwargs) -> None:
    """Usuń i dodaj od nowa – działa też przed startem harmonogramu (replace_existing działa dopiero po starcie)."""
    if scheduler.get_job(job_id):
        scheduler.remove_job(job_id)
    scheduler.add_job(*args, id=job_id, **kwargs)


def schedule_jobs(scheduler: AsyncIOScheduler, jobs: Jobs) -> None:
    """Zadania zależne od config. Wywoływane przy starcie i po przeładowaniu config (bez restartu bota)."""
    service = jobs.service
    cfg = service.cfg
    sync = scheduler.get_job("sync")
    if sync is None or sync.trigger.interval != timedelta(minutes=cfg.jira.poll_minutes):
        _replace(scheduler, "sync", jobs.sync, "interval", minutes=cfg.jira.poll_minutes)
    table = jobs.timetable()
    wanted = {name for name, _ in table}
    for name in TIMETABLE_JOBS:
        if name not in wanted and scheduler.get_job(name):
            scheduler.remove_job(name)
    for name, when in table:
        trigger = CronTrigger(hour=when.hour, minute=when.minute, timezone=service.tz)
        _replace(scheduler, name, jobs.run, trigger, args=[name])
    live = scheduler.get_job("live")
    if cfg.live_from and live is None:
        scheduler.add_job(jobs.go_live, "interval", minutes=1, id="live")
    elif not cfg.live_from and live is not None:
        scheduler.remove_job("live")


def build_scheduler(jobs: Jobs) -> AsyncIOScheduler:
    service = jobs.service
    scheduler = AsyncIOScheduler(
        timezone=service.tz,
        job_defaults={"coalesce": True, "misfire_grace_time": 3600, "max_instances": 1},
    )
    schedule_jobs(scheduler, jobs)
    scheduler.add_job(jobs.heartbeat, "interval", minutes=1, id="heartbeat")
    scheduler.add_job(jobs.backup, CronTrigger(hour=3, minute=15, timezone=service.tz), id="backup")
    assistant = jobs.bot.assistant
    if assistant is not None:

        async def reindex() -> None:
            log.info(await asyncio.to_thread(assistant.reindex))

        scheduler.add_job(reindex, CronTrigger(hour=2, minute=0, timezone=service.tz), id="reindex")
    return scheduler
