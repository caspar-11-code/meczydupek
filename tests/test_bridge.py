"""Most bot ↔ panel: przeładowanie config bez restartu, rekord stanu, kolejka próśb panelu."""

import asyncio
from datetime import date, datetime, timedelta
from types import SimpleNamespace

import yaml

from app.actions import Actions
from app.bridge import STATUS_KEY, ConfigWatcher, PanelBridge
from app.i18n import language
from app.scheduler import Jobs, build_scheduler
from app.service import CHANNEL, Service
from app.store import Store

from conftest import FakeJira, PEOPLE, config_dict, fixed
from test_bot import RecordingBot

TUESDAY = date(2026, 12, 1)


def people_with_accounts() -> dict:
    data = config_dict()
    for name, person in data["people"].items():
        if name != "Damian":
            person["jira_account_id"] = f"plan:{name}"
    return data


def write(path, data) -> None:
    path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")


def harness(tmp_path, plan, work, items, data=None, assistant=None, coroutine=None):
    """Bot z prawdziwym harmonogramem (niewystartowanym) i mostem panelu na pliku config w tmp_path."""
    config_file = tmp_path / "config.yaml"
    write(config_file, data or people_with_accounts())
    watcher = ConfigWatcher(config_file)
    cfg = watcher.load()
    service = Service(cfg, plan, Store(":memory:"), work, items=items, now=fixed(TUESDAY))

    async def main():
        bot = RecordingBot(service, Actions(service), assistant=assistant)
        try:
            jobs = Jobs(bot, tmp_path)
            scheduler = build_scheduler(jobs)
            bridge = PanelBridge(bot, jobs, scheduler, watcher, secrets={"jira": True, "discord": True})
            bridge.install()
            return await coroutine(SimpleNamespace(bot=bot, scheduler=scheduler, bridge=bridge, file=config_file))
        finally:
            await bot.close()

    return service, asyncio.run(main())


def trigger_time(scheduler, job_id):
    fields = {f.name: str(f) for f in scheduler.get_job(job_id).trigger.fields}
    return f"{int(fields['hour']):02d}:{int(fields['minute']):02d}"


def test_reload_applies_schedule_without_restart(tmp_path, plan, work, items):
    async def check(h):
        assert await h.bridge.reload() is False  # plik bez zmian
        assert h.scheduler.get_job("brief") is None
        data = people_with_accounts()
        data["schedule"] = {"daily_digest": "10:15", "team_meeting": "WED 15:00", "weekly_overview": ""}
        data["jira"]["poll_minutes"] = 20
        data["reminders"] = {"task_before_due_days": [5]}
        write(h.file, data)
        assert await h.bridge.reload() is True
        return {
            "daily": trigger_time(h.scheduler, "daily"),
            "brief": trigger_time(h.scheduler, "brief"),
            "overview": h.scheduler.get_job("overview"),
            "sync": h.scheduler.get_job("sync").trigger.interval,
            "panel": {j.id for j in h.scheduler.get_jobs()} >= {"panel_requests", "config_watch", "panel_status"},
        }

    service, result = harness(tmp_path, plan, work, items, coroutine=check)
    assert result == {
        "daily": "10:15", "brief": "14:00", "overview": None, "sync": timedelta(minutes=20), "panel": True,
    }
    assert service.cfg.reminders.task_before_due_days == [5]
    assert service.rules.cfg is service.cfg and service.people.cfg is service.cfg  # reguły na nowym configu
    status = service.store.get_json(STATUS_KEY)
    assert status["config"]["error"] is None and status["config"]["restart_pending"] == []


def test_invalid_config_keeps_previous_version(tmp_path, plan, work, items):
    async def check(h):
        data = people_with_accounts()
        data["people"]["Bartek"]["role"] = "koordynacja"  # dwie koordynacje
        data["schedule"] = {"daily_digest": "11:00"}
        write(h.file, data)
        first = await h.bridge.reload()
        second = await h.bridge.reload()  # ten sam błąd – jedna notatka
        status = h.bot.service.store.get_json(STATUS_KEY)
        errors = list(h.bot.recent_errors)
        h.file.write_text("schedule: [nie: słownik", encoding="utf-8")
        await h.bridge.reload()
        syntax = h.bot.service.store.get_json(STATUS_KEY)["config"]["error"]
        write(h.file, people_with_accounts() | {"schedule": {"daily_digest": "11:00"}})
        fixed_now = await h.bridge.reload()
        return first, second, status, errors, syntax, fixed_now, trigger_time(h.scheduler, "daily")

    service, (first, second, status, errors, syntax, fixed_now, daily) = harness(
        tmp_path, plan, work, items, coroutine=check
    )
    assert (first, second) == (False, False)
    assert "koordynacja" in status["config"]["error"] and status["config"]["error_at"]
    assert len([e for e in errors if "config.yaml" in e]) == 1
    assert "YAML" in syntax
    assert fixed_now is True and daily == "11:00"
    assert service.store.get_json(STATUS_KEY)["config"]["error"] is None


def test_restart_keys_wait_for_restart(tmp_path, plan, work, items):
    async def check(h):
        data = people_with_accounts()
        data["jira"]["site"] = "https://inna.atlassian.net"
        data["discord"]["guild_id"] = 7
        data["schedule"] = {"weekly_summary": "THU 13:00"}
        write(h.file, data)
        await h.bridge.reload()
        return trigger_time(h.scheduler, "summary")

    service, summary = harness(tmp_path, plan, work, items, coroutine=check)
    assert summary == "13:00"
    assert service.cfg.jira.site == "https://test.atlassian.net" and service.cfg.discord.guild_id == 1
    assert service.store.get_json(STATUS_KEY)["config"]["restart_pending"] == ["jira.site", "discord.guild_id"]


def test_language_waits_for_restart_and_holidays_apply_at_once(tmp_path, plan, work, items):
    async def check(h):
        data = people_with_accounts()
        data["language"] = "en"
        data["schedule"] = {"holidays_country": "DE"}
        write(h.file, data)
        assert await h.bridge.reload() is True
        return language(), h.bot.reindex_text()

    service, (lang_after, reply) = harness(tmp_path, plan, work, items, coroutine=check)
    assert service.cfg.language == "pl" and lang_after == "pl"  # komendy i wiadomości po polsku do restartu
    assert reply == "AI jest wyłączone (ai.enabled: false)."
    assert "language" in service.store.get_json(STATUS_KEY)["config"]["restart_pending"]
    assert service.cfg.schedule.holidays_country == "DE"
    # 03/05/2027: święto w Polsce, dzień roboczy w Niemczech – kalendarz podmieniony bez restartu
    assert service.calendar.is_workday(date(2027, 5, 3)) is True and service.rules.calendar is service.calendar


def test_status_record(tmp_path, plan, work, items):
    async def check(h):
        h.bot.service.store.set("last_sync", "2026-12-01T09:50:00+01:00")
        h.bridge.write_status()
        return h.bot.service.store.get_json(STATUS_KEY)

    _, status = harness(tmp_path, plan, work, items, coroutine=check)
    assert status["mode"] == "shadow" and status["mode_source"] == "config"
    assert status["items"] == len(items) and status["last_sync"].startswith("2026-12-01")
    assert status["secrets"] == {"jira": True, "discord": True}
    assert status["ai"] == {"enabled": False, "loaded": None, "fragments": None}
    assert status["version"] and status["updated"].startswith("2026-12-01T10:00")


def request(service, kind, args=None):
    return service.store.add_panel_request(kind, args, "admin", datetime(2026, 12, 1, 10, 0))


def test_requests_match_admin_commands(tmp_path, plan, work, items):
    service_ref = {}
    assistant = SimpleNamespace(reindex=lambda: "Indeks gotowy: 3 fragmentów.", approve_and_reindex=lambda names: "Zatwierdzone")

    async def check(h):
        service = h.bot.service
        service.sync = lambda: 42  # bez prawdziwej Jiry
        service_ref["s"] = service
        ids = {"sync": request(service, "sync"), "preview": request(service, "preview", {"days": 7})}
        await h.bridge.process()
        preview_text = h.bot.preview_text(7)  # przed zmianą trybu
        ids |= {
            "reindex": request(service, "reindex"),
            "approve": request(service, "reindex", {"approve": True}),
            "mode": request(service, "mode", {"mode": "live"}),
            "bad_mode": request(service, "mode", {"mode": "turbo"}),
            "unknown": request(service, "kasuj_wszystko"),
        }
        processed = 2 + await h.bridge.process(limit=20)
        return ids, processed, preview_text, list(h.bot.delivered)

    service, (ids, processed, preview_text, delivered) = harness(
        tmp_path, plan, work, items, assistant=assistant, coroutine=check
    )
    get = lambda name: service.store.panel_request(ids[name])  # noqa: E731
    assert processed == len(ids)
    assert get("sync")["status"] == "done" and get("sync")["result"]["text"] == "Odczytano elementów: 42"
    preview = get("preview")["result"]
    assert preview["text"] == preview_text  # to samo co /mdk-podglad
    assert preview["entries"] and preview["entries"][0]["day"] == "01/12/2026"
    assert {e["to"] for e in preview["entries"]} <= set(PEOPLE) | {CHANNEL}
    assert get("reindex")["result"]["text"] == "Indeks gotowy: 3 fragmentów."
    assert get("approve")["result"]["text"] == "Zatwierdzone"
    mode = get("mode")["result"]
    assert service.mode == "live" and mode["text"].startswith("Tryb: live. Wysyłam jednorazowe listy zadań:")
    assert mode["sent"] > 0 and delivered and all(name != CHANNEL for name, _ in delivered)
    assert get("bad_mode")["status"] == "error" and get("bad_mode")["result"]["text"] == "Tryb: shadow albo live."
    assert get("unknown")["status"] == "error"
    assert service.store.get_json(STATUS_KEY)["mode_source"] == "baza"


def test_check_people_and_errors(tmp_path, plan, work, items):
    jira = FakeJira(unassignable={"plan:Tomek"})

    async def check(h):
        service = h.bot.service

        async def member_status(discord_id):
            return {100: "ok", 101: "ok", 102: "missing"}.get(discord_id, "unknown")

        h.bot.member_status = member_status
        no_jira = request(service, "sync")
        await h.bridge.process()
        service.client = jira
        people = request(service, "check_people")
        await h.bridge.process()
        return service.store.panel_request(no_jira), service.store.panel_request(people)

    data = people_with_accounts()
    data["people"]["Franek"]["jira_account_id"] = ""
    _, (no_jira, people) = harness(tmp_path, plan, work, items, data=data, coroutine=check)
    assert no_jira["status"] == "error" and no_jira["result"]["text"].startswith("Bot jeszcze łączy się z Jirą")
    result = people["result"]["people"]
    assert result["Bartek"] == {"jira": "ok", "discord": "ok"}
    assert result["Michał"] == {"jira": "ok", "discord": "missing"}
    assert result["Tomek"]["jira"] == "missing" and result["Franek"]["jira"] == "not_set"


def test_interrupted_requests_after_restart(tmp_path):
    store = Store(tmp_path / "bot.db")
    first = store.add_panel_request("reindex", {}, "admin", datetime(2026, 12, 1, 10, 0))
    store.claim_panel_request(datetime(2026, 12, 1, 10, 0, 5))
    assert store.interrupt_panel_requests(datetime(2026, 12, 1, 10, 5)) == 1
    request = store.panel_request(first)
    assert request["status"] == "error" and request["result"]["text"] == "Przerwane restartem bota."
    assert store.claim_panel_request(datetime(2026, 12, 1, 10, 6)) is None
    # Drugi proces (panel) widzi te same prośby przez wspólny plik bazy.
    other = Store(tmp_path / "bot.db")
    assert [r["id"] for r in other.panel_requests()] == [first]


def test_task_actions_from_panel(tmp_path, plan, work):
    """Prośba `task` z panelu: te same funkcje co komendy Discorda, w imieniu koordynacji, z loginem w komentarzu."""
    import json

    from app.seed_items import FAKE_SCHEMA
    from tools.jira_seed import Seeder

    config_file = tmp_path / "config.yaml"
    write(config_file, people_with_accounts())
    watcher = ConfigWatcher(config_file)
    cfg = watcher.load()
    jira = FakeJira()
    seeder = Seeder(jira, FAKE_SCHEMA, plan.data, cfg, tmp_path / "jira_map.json", out=lambda _: None)
    seeder.load()
    assert seeder.run_create()
    service = Service(cfg, plan, Store(":memory:"), work, client=jira, schema=FAKE_SCHEMA, now=fixed(date(2026, 12, 7)))
    service.sync()
    service.store.set("mode", "live")  # powiadomienia do osób jak przy komendach w trybie live

    async def main():
        bot = RecordingBot(service, Actions(service))
        try:
            jobs = Jobs(bot, tmp_path)
            bridge = PanelBridge(bot, jobs, build_scheduler(jobs), watcher)
            from app.actions import Actor

            bot.actions.dodaj(Actor("Tomek"), "Sprawdzić nowe karty w testach")
            proposal = max(service.items.values(), key=lambda i: int(i.key.split("-")[1])).key
            add = lambda args: service.store.add_panel_request("task", args, "admin", service.now())  # noqa: E731
            ids = {
                "coord": add({"action": "accept", "ref": proposal, "person": "Damian", "window": "01/2027"}),
                "accept": add({"action": "accept", "ref": proposal, "person": "Tomek", "window": "01/2027–02/2027"}),
                "block": add({"action": "blocked", "ref": "R1-01", "reason": "czekamy na karty od partnera"}),
                "unblock": add({"action": "unblock", "ref": "R1-01"}),
                "move": add({"action": "move", "ref": "R1-01", "month": "02/2027", "reason": "więcej modeli"}),
                "done": add({"action": "done", "ref": "R1-02", "comment": "gotowe w repozytorium"}),
                "obsolete": add({"action": "obsolete", "ref": "R1-03", "reason": "zakres odpadł"}),
                "unknown": add({"action": "delete", "ref": "R1-01"}),
            }
            await bridge.process(limit=20)
            return proposal, ids, list(bot.delivered)
        finally:
            await bot.close()

    proposal, ids, delivered = asyncio.run(main())
    get = lambda name: service.store.panel_request(ids[name])  # noqa: E731
    assert get("coord")["status"] == "error" and get("coord")["result"]["text"] == "Koordynacji nie przypisujemy zadań."
    assert get("accept")["status"] == "done" and get("accept")["result"]["text"].startswith("Zaakceptowane:")
    accepted = service.items[proposal]
    assert accepted.assignee_id == "plan:Tomek" and "do-akceptacji" not in accepted.labels
    assert (accepted.start, accepted.due) == (date(2027, 1, 1), date(2027, 2, 28))
    r101 = next(i for i in service.items.values() if i.plan_id == "R1-01")
    assert get("block")["status"] == "done" and get("unblock")["status"] == "done"
    assert r101.status == "in_progress" and "prosba-o-przesuniecie" in r101.labels
    assert next(i for i in service.items.values() if i.plan_id == "R1-02").status == "done"
    assert get("obsolete")["status"] == "done" and "nieaktualne" in get("obsolete")["result"]["text"]
    assert next(i for i in service.items.values() if i.plan_id == "R1-03").obsolete
    assert get("unknown")["status"] == "error"
    comment = json.dumps(jira.last_comment(proposal), ensure_ascii=False)
    assert "przez panel administratora: admin" in comment and "przez Discord" not in comment
    # powiadomienia jak przy komendach; o koordynacji – „koordynacja”, nie imię
    texts = [text for _, text in delivered]
    assert any("zgłasza koordynacja" in text for text in texts)
    assert any(name == "Tomek" and "Nowe zadanie dla Ciebie" in text for name, text in delivered)
    assert not any("Damian" in text for text in texts), delivered


def test_reject_proposal_from_panel(tmp_path, plan, work):
    """Prośba `task` z akcją reject: etykieta „odrzucone”, Gotowe, bot przestaje pokazywać, zgłaszający dostaje wiadomość."""
    from app.seed_items import FAKE_SCHEMA
    from tools.jira_seed import Seeder

    config_file = tmp_path / "config.yaml"
    write(config_file, people_with_accounts())
    watcher = ConfigWatcher(config_file)
    cfg = watcher.load()
    jira = FakeJira()
    seeder = Seeder(jira, FAKE_SCHEMA, plan.data, cfg, tmp_path / "jira_map.json", out=lambda _: None)
    seeder.load()
    assert seeder.run_create()
    service = Service(cfg, plan, Store(":memory:"), work, client=jira, schema=FAKE_SCHEMA, now=fixed(date(2026, 12, 7)))
    service.sync()
    service.store.set("mode", "live")

    async def main():
        bot = RecordingBot(service, Actions(service))
        try:
            jobs = Jobs(bot, tmp_path)
            bridge = PanelBridge(bot, jobs, build_scheduler(jobs), watcher)
            from app.actions import Actor

            bot.actions.dodaj(Actor("Tomek"), "Sprawdzić nowe karty w testach")
            proposal = max(service.items.values(), key=lambda i: int(i.key.split("-")[1])).key
            add = lambda args: service.store.add_panel_request("task", args, "admin", service.now())  # noqa: E731
            ids = {
                "reject": add({"action": "reject", "ref": proposal, "reason": "dubel R4-02"}),
                "again": add({"action": "reject", "ref": proposal}),
            }
            await bridge.process(limit=20)
            return proposal, ids, list(bot.delivered)
        finally:
            await bot.close()

    proposal, ids, delivered = asyncio.run(main())
    first, again = (service.store.panel_request(ids[k]) for k in ("reject", "again"))
    assert first["status"] == "done" and first["result"]["text"].startswith("Odrzucone:")
    assert first["result"]["action"] == "reject" and "Tomek dostanie o tym wiadomość." in first["result"]["text"]
    assert again["status"] == "error"  # drugi raz – bot już go nie pokazuje
    assert proposal not in service.items and proposal not in (service.store.load_items("last") or {})
    assert jira.issues[proposal]["fields"]["labels"] == ["odrzucone"]
    assert [(name, text) for name, text in delivered if "odrzucona" in text] == [
        ("Tomek", next(text for _, text in delivered if "odrzucona" in text))
    ]
    assert any("Powód: dubel R4-02" in text for _, text in delivered)
    assert not any("Damian" in text for _, text in delivered), delivered
