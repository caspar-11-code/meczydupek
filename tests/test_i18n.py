"""Język bota (language: pl | en): kompletność tłumaczeń, komendy po angielsku, teksty bez polskich resztek."""

import asyncio
import re
from dataclasses import replace
from datetime import date

import pytest

from app import i18n
from app.actions import Actions, Actor
from app.bot import MeczydupekBot
from app.config import Config
from app.content_filter import is_forbidden
from app.i18n import COMMANDS, PARAMS, set_language, tr
from app.i18n_check import fields, scan
from app.i18n_en import EN
from app.messages import Formatter
from app.seed_items import plan_items, preview_config
from app.service import Service
from app.store import Store

from conftest import config_dict, fixed

POLISH_LETTERS = re.compile(r"[ąćęłńóśźżĄĆĘŁŃÓŚŹŻ]")
# Słowa z polskich szablonów – po angielsku nie mogą zostać w tekście bota.
POLISH_WORDS = re.compile(
    r"\b(termin\w*|zadani\w*|decyzj\w*|gotowe|zablokowan\w*|przypomin\w*|komend\w*|osoba|lider\w*|koordynacj\w*|"
    r"zespol\w*|tydzien|miesiac|wszystko|brak|albo|jest|dla|odpowiada\w*|wspiera\w*|startuj\w*|koncz\w*|"
    r"pomysl\w*|ustalen\w*|podsumowani\w*|okno|opis|status\s+w\s+toku|w\s+toku|do\s+zrobienia)\b",
    re.IGNORECASE,
)
PEOPLE = ("Damian", "Bartek", "Michał", "Tomek", "Franek")
DISCORD_NAME = re.compile(r"^[-_a-z0-9]{1,32}$")
SYSTEM_KEY = next(k for k in EN if k.startswith("Jesteś asystentem"))


def leftovers(text: str) -> list[str]:
    """Polskie resztki po usunięciu danych (imiona) – w tekście angielskim ma nie być nic."""
    for name in PEOPLE:
        text = text.replace(name, "")
    text = re.sub(r"(?m)^Labels: .*$", "", text)  # etykiety z Jiry = dane
    found = POLISH_LETTERS.findall(text) + POLISH_WORDS.findall(text)
    if "{" in text or "}" in text:
        found.append("{…}")
    return found


# --- słownik ------------------------------------------------------------------------


def test_every_text_is_translated():
    keys, loose, errors = scan()
    assert not errors, errors
    assert not loose, f"polskie napisy poza tr()/N_(): {loose}"
    assert sorted(k for k in keys if k not in EN) == []
    assert sorted(k for k in EN if k not in keys) == [], "nieużywane wpisy w app/i18n_en.py"


def test_translations_keep_fields_and_have_no_polish():
    for pl, en in EN.items():
        assert fields(pl) == fields(en), pl
        assert not POLISH_LETTERS.search(en), en
        assert en.strip(), pl


def test_english_texts_use_english_commands():
    english = set(COMMANDS.values())
    polish = set(COMMANDS) - english
    for en in EN.values():
        for name in re.findall(r"(?<![\w}<.])/([a-z][a-z-]*)", en):
            assert name in english, (name, en)
            assert name not in polish, (name, en)


def test_bot_texts_pass_the_content_filter():
    """Własne teksty bota nie mogą wpaść w bezpiecznik (sanitize zamieniłby je na „pominięto”)."""
    for pl, en in EN.items():
        if pl == SYSTEM_KEY:  # polecenie dla modelu wymienia zakazane tematy – nie trafia do ludzi
            continue
        assert not is_forbidden(pl), pl
        assert not is_forbidden(en), en


@pytest.mark.parametrize("text", [
    "What's the budget for this?", "How many hours did it take?", "add story points", "our hourly rate",
    "send the invoice", "the contract with the partner", "time tracking report", "estimate the effort",
    "overtime next week", "how much does the server cost", "person-days for R2",
])
def test_english_content_filter(text):
    assert is_forbidden(text)


@pytest.mark.parametrize("text", [
    "Deadline moved to 03/2027", "Reminders go out on working days", "Payment module review",
    "the learning rate of the model", "Ask for a different deadline",
])
def test_english_content_filter_allows_normal_text(text):
    assert not is_forbidden(text)


# --- przełączanie języka -------------------------------------------------------------


def test_language_from_config_and_default():
    assert Config.model_validate(config_dict()).language == "pl"
    assert i18n.language() == "pl"
    cfg = Config.model_validate({**config_dict(), "language": "en"})
    assert cfg.language == "en" and i18n.language() == "en"
    assert cfg.jira.custom_names.decision_type == "Decision" and cfg.jira.custom_names.support_field == "Support"
    with pytest.raises(ValueError):
        Config.model_validate({**config_dict(), "language": "de"})


def test_english_config_accepts_coordinator_role():
    data = config_dict()
    data["people"]["Damian"]["role"] = "coordinator"
    data["leaders"]["PR"] = "coordinator"
    cfg = Config.model_validate({**data, "language": "en"})
    assert cfg.coordinator == "Damian" and cfg.leaders["PR"] == "koordynacja"


def test_tr_and_polish_source():
    assert tr("Gotowe") == "Gotowe"
    set_language("en")
    assert tr("Gotowe") == "Done"
    assert tr("tekst spoza słownika") == "tekst spoza słownika"
    assert i18n.cmd("zrobione") == "done" and i18n.param("powod") == "reason" and i18n.choice("tydzien") == "week"


def test_holiday_country(plan):
    cfg = Config.model_validate({**config_dict(), "schedule": {"holidays_country": "GB"}})
    service = Service(cfg, plan, Store(":memory:"), items={})
    assert not service.calendar.is_workday(date(2026, 12, 28))  # Boxing Day (przeniesiony) w GB
    assert Service(Config.model_validate(config_dict()), plan, Store(":memory:"), items={}).calendar.is_workday(date(2026, 12, 28))


# --- bot po angielsku ----------------------------------------------------------------


@pytest.fixture
def en_service(plan):
    cfg = preview_config(Config.model_validate({**config_dict(), "language": "en"}))
    items = plan_items(plan.data, cfg)
    # Tytuły z planu są po polsku (dane) – w testach zastępujemy je neutralnymi.
    items = {k: replace(i, summary=f"{i.plan_id or ''} Sample title".strip(), description="") for k, i in items.items()}
    srv = Service(cfg, plan, Store(":memory:"), items=items, now=fixed(date(2026, 12, 1)))
    srv.store.set_json("baseline_done", [k for k, i in items.items() if i.done or i.kind == "idea"])
    assert i18n.language() == "en"
    return srv


def commands_of(service, assistant=None):
    async def main():
        bot = MeczydupekBot(service, Actions(service), assistant=assistant)
        try:
            return {c.name: c.to_dict(bot.tree) for c in bot.tree.get_commands(guild=bot.guild_object)}
        finally:
            await bot.close()

    return asyncio.run(main())


def test_english_command_names_fields_and_choices(en_service):
    commands = commands_of(en_service, assistant=object())
    assert set(commands) == set(COMMANDS.values())
    english_params = set(PARAMS.values())
    for name, payload in commands.items():
        assert DISCORD_NAME.match(name), name
        assert payload["description"] and not POLISH_LETTERS.search(payload["description"]), name
        for option in payload.get("options", []):
            assert option["name"] in english_params, (name, option["name"])
            assert not POLISH_LETTERS.search(option.get("description", "")), (name, option)
            for item in option.get("choices", []):
                assert item["name"] in i18n.CHOICES.values(), (name, item)
    assert [c["name"] for c in commands["my-tasks"]["options"][0]["choices"]] == ["week", "month", "all"]
    assert [c["value"] for c in commands["my-tasks"]["options"][0]["choices"]] == ["tydzien", "miesiac", "wszystko"]
    assert [o["name"] for o in commands["reschedule"]["options"]] == ["id", "month", "reason"]
    assert [o["name"] for o in commands["away"]["options"]] == ["from", "to", "person"]


def test_polish_commands_unchanged(service):
    commands = commands_of(service, assistant=object())
    assert set(commands) == set(COMMANDS)
    assert [o["name"] for o in commands["przesun"]["options"]] == ["id", "miesiac", "powod"]
    assert [c["name"] for c in commands["moje"]["options"][0]["choices"]] == ["tydzien", "miesiac", "wszystko"]


def test_english_messages_have_no_polish_leftovers(en_service):
    srv = en_service
    srv.fmt = Formatter(srv.cfg.jira.site)
    srv.reports.milestones_ahead = lambda today, count=2: ["01/2027 – Sample milestone"][:count]  # nazwy z planu = dane
    texts = []
    for day in (date(2026, 12, 1), date(2026, 12, 7), date(2027, 1, 4), date(2027, 2, 15), date(2027, 3, 1)):
        srv._now = fixed(day)
        srv.store.set("mode", "live")
        texts += [o.text for o in srv.daily(day) + srv.overview(day) + srv.summary(day, export=False) + srv.launch(day)]
        texts.append(srv.reports.monthly_overview(day, srv.items))
        texts.append(srv.reports.weekly_overview(day, srv.items))
    from datetime import time

    texts.append(srv.reports.meeting_brief(date(2027, 2, 16), time(17), srv.items, set()))
    actions = Actions(srv)
    for name in ("Bartek", "Michał", "Tomek", "Franek"):
        for scope in ("tydzien", "miesiac", "wszystko"):
            texts.append(actions.moje(Actor(name), scope).reply)
    texts += [actions.ustalenia().reply, actions.ustalone().reply, actions.plan().reply, actions.pomoc(admin=True, ai=True).reply]
    texts += [actions.zadanie(ref).reply for ref in ("R1-02", "R5-04", "Z1", "U19")]
    texts.append(srv.reports.changes({}, srv.items)[0])
    assert len(texts) > 40
    for text in texts:
        assert leftovers(text) == [], text


def test_english_reminder_wording(en_service):
    srv = en_service
    srv.store.set("mode", "live")
    day = date(2027, 2, 15)
    srv._now = fixed(day)
    texts = [o.text for o in srv.daily(day)]
    assert texts and all(t.startswith(("Hi ", "AssPainer won't let go")) for t in texts if not t.startswith("One-time"))
    joined = "\n".join(texts)
    assert "/done " in joined and "/zrobione" not in joined
    assert "**Overdue:**" in joined or "**Deadlines:**" in joined


def test_english_errors_and_refusal(en_service):
    actions = Actions(en_service)
    from app.actions import ActionError

    with pytest.raises(ActionError, match="I don't handle that"):
        actions.zrobione(Actor("Bartek"), "R1-02", "what is the budget")
    with pytest.raises(ActionError, match="couldn't find"):
        actions.zadanie("R9-99")
    with pytest.raises(ActionError, match=r"MM/YYYY"):
        actions.przesun(Actor("Bartek"), "R1-02", "2027-03", "reason")


def test_excluded_file_names_follow_language():
    """Pomijane nazwy plików: po angielsku angielska lista, po polsku polska i angielska; lista z config wygrywa."""
    from app.ai.documents import list_documents
    from app.config import EXCLUDE_NAMES_EN, EXCLUDE_NAMES_PL, Config
    from app.i18n import set_language
    from tests.conftest import config_dict

    try:
        en = Config.model_validate({**config_dict(), "language": "en"})
        assert en.ai.exclude_name_patterns == EXCLUDE_NAMES_EN
        assert not set(EXCLUDE_NAMES_PL) & set(en.ai.exclude_name_patterns)
        own = Config.model_validate({**config_dict(), "language": "en", "ai": {"exclude_name_patterns": ["secret"]}})
        assert own.ai.exclude_name_patterns == ["secret"]
        set_language("pl")
        pl = Config.model_validate(config_dict())
        assert pl.ai.exclude_name_patterns[:len(EXCLUDE_NAMES_PL)] == EXCLUDE_NAMES_PL
        assert set(EXCLUDE_NAMES_EN) <= set(pl.ai.exclude_name_patterns)
    finally:
        set_language("pl")


def test_skip_reason_translated(tmp_path):
    from app.ai.documents import list_documents
    from app.i18n import set_language

    (tmp_path / "Q3 budget.xlsx").write_text("x", encoding="utf-8")
    try:
        set_language("en")
        _, skipped = list_documents(tmp_path, ["budget"])
        assert skipped[0][1] == "name contains “budget”"
        set_language("pl")
        _, skipped = list_documents(tmp_path, ["budget"])
        assert skipped[0][1] == "nazwa zawiera „budget”"
    finally:
        set_language("pl")
