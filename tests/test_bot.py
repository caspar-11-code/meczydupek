import asyncio
from datetime import date
from types import SimpleNamespace

from app.actions import Actions, Result
from app.bot import ADMIN_ONLY, NOT_TEAM, MeczydupekBot
from app.scheduler import Jobs, build_scheduler
from app.service import CHANNEL, Outgoing

from conftest import fixed

TEAM_COMMANDS = {
    "moje", "zadanie", "wtoku", "zrobione", "blokada", "odblokuj", "nieaktualne", "przesun", "pomysl", "dodaj", "akceptuj",
    "ustalenia", "ustalone", "podsumowanie", "urlop", "plan", "pomoc",
}
ADMIN_COMMANDS = {"mdk-status", "mdk-sync", "mdk-podglad", "mdk-oglos", "mdk-tryb", "mdk-reindeks"}


class FakeInteraction:
    def __init__(self, user_id, roles=(), guild_id=1, name="Ktoś"):
        self.guild_id = guild_id
        self.user = SimpleNamespace(id=user_id, roles=[SimpleNamespace(name=r) for r in roles], display_name=name)
        self.sent = []
        self.response = SimpleNamespace(send_message=self._send, defer=self._defer)
        self.followup = SimpleNamespace(send=self._send)
        self.edits = []

    async def edit_original_response(self, content):
        self.edits.append(content)

    async def _send(self, text, **kwargs):
        assert kwargs.get("ephemeral") is True
        self.sent.append(text)

    async def _defer(self, **kwargs):
        assert kwargs.get("ephemeral") is True


class RecordingBot(MeczydupekBot):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.delivered = []

    async def send_person(self, name, text):
        self.delivered.append((name, text))
        return True

    async def send_channel(self, text):
        self.delivered.append((CHANNEL, text))
        return True


def run(coroutine_factory, service, assistant=None):
    async def main():
        bot = RecordingBot(service, Actions(service), assistant=assistant)
        try:
            return await coroutine_factory(bot)
        finally:
            await bot.close()

    return asyncio.run(main())


def test_commands_registered_for_guild(service):
    async def check(bot):
        commands = {c.name: c for c in bot.tree.get_commands(guild=bot.guild_object)}
        payload = commands["zadanie"].to_dict(bot.tree)
        assert [o["name"] for o in payload["options"]] == ["id"]
        assert commands["mdk-tryb"].default_permissions.administrator
        return set(commands)

    assert run(check, service) == TEAM_COMMANDS | ADMIN_COMMANDS


def test_reindex_command_approves_documents(service):
    calls = []
    assistant = SimpleNamespace(
        reindex=lambda: calls.append("pokaz") or "Indeks gotowy",
        approve_and_reindex=lambda names: calls.append("zatwierdz") or "Zatwierdzone",
    )
    coordinator, member = FakeInteraction(100), FakeInteraction(101)

    async def check(bot):
        command = {c.name: c for c in bot.tree.get_commands(guild=bot.guild_object)}["mdk-reindeks"]
        option = command.to_dict(bot.tree)["options"][0]
        await command.callback(coordinator)
        await command.callback(coordinator, nowe="zatwierdz")
        await command.callback(member, nowe="zatwierdz")
        return option["name"], [c["value"] for c in option["choices"]], option.get("required", False)

    assert run(check, service, assistant=assistant) == ("nowe", ["pokaz", "zatwierdz"], False)
    assert calls == ["pokaz", "zatwierdz"]
    assert coordinator.sent == ["Indeks gotowy", "Zatwierdzone"] and member.sent == [ADMIN_ONLY]


def test_ai_commands_only_with_assistant(service):
    async def check(bot):
        return {c.name for c in bot.tree.get_commands(guild=bot.guild_object)}

    assert {"zapytaj", "podpowiedz"} <= run(check, service, assistant=object())


def test_access_rules(service):
    outsider = FakeInteraction(999, roles=["inny dział"])
    other_guild = FakeInteraction(102, guild_id=5)
    team_member = FakeInteraction(999, roles=["zespol"])
    admin_try = FakeInteraction(101)

    async def check(bot):
        for interaction in (outsider, other_guild):
            await bot.execute(interaction, "plan", lambda a: Result("x"))
        await bot.execute(team_member, "plan", lambda a: Result(f"ok {a.name} {a.known}"))
        await bot.execute(admin_try, "mdk-sync", lambda a: Result("x"), admin=True)

    run(check, service)
    not_team = NOT_TEAM.format(project="PROJ")
    assert outsider.sent == [not_team] and other_guild.sent == [not_team]
    assert team_member.sent == ["ok Ktoś (@999) False"]
    assert admin_try.sent == [ADMIN_ONLY]


def test_errors_become_messages(service):
    interaction = FakeInteraction(102)

    async def check(bot):
        await bot.execute(interaction, "wtoku", lambda a: bot.actions.zadanie("R9-99"))
        await bot.execute(interaction, "plan", lambda a: 1 / 0)

    run(check, service)
    assert interaction.sent[0].startswith("Nie znalazłem")
    assert interaction.sent[1].startswith("Coś poszło nie tak")


def test_shadow_delivery_and_marking(service):
    async def check(bot):
        out = Outgoing("Bartek", "Test", ("klucz",))
        assert await bot.dispatch_outgoing(out, date(2026, 12, 1))
        return bot.delivered

    delivered = run(check, service)
    assert delivered == [("Damian", "[do: Bartek] Test")]
    assert service.already_sent("klucz")


def test_status_uses_polish_dates(service):
    service.store.set("last_sync", "2026-11-28T23:00:43+01:00")

    async def check(bot):
        return bot.status_text()

    text = run(check, service)
    assert "Ostatni odczyt Jiry: 28/11/2026 23:00" in text


def test_scheduler_and_daily_job(service, tmp_path):
    service._now = fixed(date(2026, 12, 31), hour=9)
    service.sync = lambda: 0  # bez prawdziwej Jiry

    async def check(bot):
        jobs = Jobs(bot, tmp_path)
        scheduler = build_scheduler(jobs)
        ids = {job.id for job in scheduler.get_jobs()}
        assert {"sync", "changes", "overview", "daily", "token", "summary", "heartbeat", "backup"} <= ids
        await jobs.run("daily")
        await jobs.run("daily")  # druga próba nic nie wysyła
        await jobs.heartbeat()
        await jobs.backup()
        return bot.delivered

    delivered = run(check, service)
    names = [text.split("]")[0] for _, text in delivered]
    assert names and len(names) == len(set(names))
    assert (tmp_path / "heartbeat").exists()
    assert list((tmp_path / "backups").glob("meczydupek_*.db"))


def test_scheduler_follows_schedule_config(service, tmp_path):
    from datetime import datetime

    schedule = service.cfg.schedule
    schedule.daily_digest, schedule.weekly_overview, schedule.team_meeting = None, None, "TUE 17:00"
    service.cfg.live_from = datetime(2026, 12, 1, 8, 30)
    service._now = fixed(date(2026, 12, 1), hour=16)
    service.sync = lambda: 0

    async def check(bot):
        jobs = Jobs(bot, tmp_path)
        ids = {job.id for job in build_scheduler(jobs).get_jobs()}
        assert {"brief", "daily", "token", "live", "summary"} <= ids and "overview" not in ids
        await jobs.go_live()
        await jobs.go_live()  # tylko raz
        await jobs.run("brief")
        await jobs.run("brief")
        await jobs.run("daily")
        return bot.delivered

    delivered = run(check, service)
    assert service.mode == "live"
    starts = [name for name, text in delivered if text.startswith(f"Cześć {name}! Męczydupek zaczyna")]
    assert starts and len(starts) == len(set(starts)) and "Damian" not in starts
    assert [text for name, text in delivered if "Tryb live od 01/12/2026 08:30" in text]
    assert len([1 for name, text in delivered if name == CHANNEL and text.startswith("Dziś o 17:00")]) == 1
    assert not [name for name, text in delivered if "Przypominajka" in text]


def test_jobs_skip_outside_working_hours(service, tmp_path):
    service._now = fixed(date(2026, 12, 31), hour=7)

    async def check(bot):
        await Jobs(bot, tmp_path).run("daily")
        return bot.delivered

    assert run(check, service) == []


def test_main_module_imports():
    import app.main  # noqa: F401


def test_ask_shows_answer_while_writing(service):
    def ask(person, question, progress):
        progress("⏳ Model AI uruchamia się")
        progress("R7 prowadzi ▌")
        return "R7 prowadzi Bartek."

    assistant = SimpleNamespace(ask=ask)
    member = FakeInteraction(101)

    async def check(bot):
        command = {c.name: c for c in bot.tree.get_commands(guild=bot.guild_object)}["zapytaj"]
        await command.callback(member, pytanie="Kto prowadzi R7?")

    run(check, service, assistant=assistant)
    assert member.edits == ["⏳ Model AI uruchamia się", "R7 prowadzi ▌", "R7 prowadzi Bartek."]
    assert member.sent == []  # podgląd zamienił się w odpowiedź, bez drugiej wiadomości
