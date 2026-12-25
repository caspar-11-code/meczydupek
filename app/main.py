"""Uruchomienie bota: python -m app.main"""

from __future__ import annotations

import asyncio
import logging
import sys
import time
from datetime import datetime, timedelta
from logging.handlers import RotatingFileHandler
from pathlib import Path

import discord

from .actions import Actions
from .bot import MeczydupekBot
from .bridge import ConfigWatcher, PanelBridge
from .config import ROOT, ConfigError, config_path, data_dir, load_secrets
from .discovery import SchemaError, discover
from .i18n import tr
from .jira_client import JiraAuthError, JiraClient, JiraError
from .plan import Plan
from .scheduler import Jobs, beat, build_scheduler, start_watchdog
from .service import Service
from .store import Store

log = logging.getLogger("meczydupek")


def setup_logging(data: Path) -> None:
    folder = data / "logs"
    folder.mkdir(parents=True, exist_ok=True)
    handlers = [
        logging.StreamHandler(sys.stdout),
        RotatingFileHandler(folder / "bot.log", maxBytes=2_000_000, backupCount=5, encoding="utf-8"),
    ]
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s", handlers=handlers)
    for noisy in ("httpx", "httpcore", "discord.gateway", "apscheduler"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def plan_path(data: Path) -> Path:
    path = data / "plan_seed.json"
    return path if path.exists() else ROOT / "data" / "plan_seed.json"


async def run() -> None:
    data = data_dir()
    setup_logging(data)
    watcher = ConfigWatcher(config_path())  # przeładowanie config bez restartu (np. zmiany z panelu)
    cfg = watcher.load()
    secrets = load_secrets()
    problems = []
    if not secrets.jira_token:
        problems.append(tr("brak JIRA_TOKEN w .env"))
    if not secrets.discord_token:
        problems.append(tr("brak DISCORD_TOKEN w .env"))
    if not cfg.discord.guild_id:
        problems.append(tr("brak discord.guild_id w config.yaml"))
    if not cfg.people[cfg.coordinator].discord_id:
        problems.append(tr("brak discord_id koordynacji ({name}) w config.yaml").format(name=cfg.coordinator))
    if problems:
        raise ConfigError(tr("Bot nie wystartuje: {problems}").format(problems="; ".join(problems)))

    plan = Plan.load(plan_path(data))
    store = Store(data / "meczydupek.db")
    client = JiraClient(cfg.jira.base_url, secrets.jira_token)
    service = Service(cfg, plan, store, client=client)
    assistant = None
    if cfg.ai.enabled:
        from .ai.assistant import Assistant  # importy AI tylko, gdy włączone

        assistant = Assistant.create(service, data)
        service.commentator = assistant.summary_comment
    actions = Actions(service, assistant)
    beat(data)

    bot: MeczydupekBot
    tasks: list[asyncio.Task] = []

    async def connect_jira(jobs: Jobs) -> None:
        delay = 30
        while True:
            try:
                service.schema = await asyncio.to_thread(discover, client, cfg)
                count = await asyncio.to_thread(service.sync)
                log.info("Jira: projekt %s, elementów: %d", cfg.jira.project_key, count)
                return
            except JiraAuthError:
                log.error("Jira odrzuca token")
                await bot.alert_auth()
                delay = 300
            except (JiraError, SchemaError) as exc:
                log.error("Jira niedostępna: %s", exc)
                bot.note_error(str(exc)[:200])
                delay = 120
            await asyncio.sleep(delay)

    async def on_first_ready() -> None:
        jobs = Jobs(bot, data)
        scheduler = build_scheduler(jobs)
        scheduler.start()
        start_watchdog(data)
        secrets_set = {"jira": bool(secrets.jira_token), "discord": bool(secrets.discord_token)}
        PanelBridge(bot, jobs, scheduler, watcher, secrets=secrets_set).install()

        async def startup() -> None:
            await connect_jira(jobs)
            last = store.get("last_start_notice")
            now = service.now()
            if not last or now - datetime.fromisoformat(last) >= timedelta(hours=1):
                store.set("last_start_notice", now.isoformat())
                await bot.notify_coordinator(
                    tr("Męczydupek wystartował (tryb {mode}, elementów z Jiry: {count}).").format(
                        mode=service.mode, count=len(service.items)
                    )
                )
            await jobs.catch_up()

        tasks.append(asyncio.create_task(startup()))  # referencja, żeby zadanie nie zniknęło

    bot = MeczydupekBot(service, actions, assistant=assistant, on_first_ready=on_first_ready)
    async with bot:
        await bot.start(secrets.discord_token)


def main() -> None:
    try:
        asyncio.run(run())
    except ConfigError as exc:
        print(exc, file=sys.stderr)
        sys.exit(2)
    except discord.LoginFailure:
        log.error("Discord odrzucił token – sprawdź DISCORD_TOKEN w .env.")
        if not sys.stdout.isatty():
            time.sleep(60)  # w kontenerze: bez pętli szybkich restartów i zapytań
        sys.exit(2)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
