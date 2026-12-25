"""Harmonogram: brief przed spotkaniem zespołu, wyłączane przypominajki, zaplanowane przejście na live."""

import re
from datetime import date, datetime, time, timedelta

import pytest

from app.config import Config, ScheduleConfig
from app.messages import DISCORD_LIMIT
from app.service import CHANNEL

from conftest import config_dict, fixed

TUESDAY = date(2026, 12, 1)  # fixture `service`: wtorek 01/12/2026, 10:00


def test_schedule_parsing():
    schedule = ScheduleConfig(daily_digest="", weekly_overview=" ", team_meeting="TUE 17:00")
    assert schedule.daily_digest is None and schedule.weekly_overview is None
    assert schedule.daily_time == time(9, 0)
    assert schedule.brief_time == time(16, 0)
    assert ScheduleConfig(team_meeting="TUE 17:00", meeting_brief_before=30).brief_time == time(16, 30)
    assert ScheduleConfig(team_meeting="TUE 08:30").brief_time == time(8, 0)  # nie przed godzinami pracy
    assert ScheduleConfig().brief_time is None
    with pytest.raises(ValueError):
        ScheduleConfig(team_meeting="wtorek 17")


def test_live_from_parsing():
    assert Config.model_validate(config_dict() | {"live_from": "03/12/2026 08:30"}).live_from == datetime(2026, 12, 3, 8, 30)
    assert Config.model_validate(config_dict() | {"live_from": ""}).live_from is None
    with pytest.raises(ValueError):
        Config.model_validate(config_dict() | {"live_from": "2026-12-03"})


def test_brief_before_meeting(service):
    service.cfg.schedule.team_meeting = "TUE 17:00"
    [out] = service.brief(TUESDAY)
    text = out.text
    assert out.to == CHANNEL
    assert text.startswith("Dziś o 17:00 spotkanie zespołu – krótki brief (01/12/2026):")
    assert "**Do przegadania:**" in text and text.endswith("Szczegóły: /moje · /ustalenia · /podsumowanie")
    assert len(text) < DISCORD_LIMIT  # jedna wiadomość
    assert "Damian" not in text
    assert not re.search(r"\d{4}-\d{2}-\d{2}", text)  # daty tylko DD/MM/RRRR
    assert all(line.startswith(("Dziś o", "- ", "**Do przegadania:**", "Szczegóły:")) for line in text.split("\n"))
    service.mark_delivered(out, TUESDAY)
    assert service.brief(TUESDAY) == []  # raz na spotkanie
    assert service.brief(TUESDAY + timedelta(days=1)) == []  # środa


def test_brief_not_after_meeting_start_or_on_holiday(service):
    service.cfg.schedule.team_meeting = "TUE 17:00"
    service._now = fixed(TUESDAY, hour=17)
    assert service.brief(TUESDAY) == []
    assert service.brief(TUESDAY + timedelta(days=7))  # podgląd przyszłego spotkania
    service.cfg.schedule.team_meeting = "WED 17:00"
    assert service.brief(date(2026, 11, 11)) == []  # środa, święto


def test_brief_off_by_default(service):
    assert service.brief(TUESDAY) == []
    assert all(out.to != CHANNEL or "spotkanie zespołu" not in out.text for _, out in service.preview(TUESDAY, 7))


def test_brief_in_preview(service):
    service.cfg.schedule.team_meeting = "TUE 17:00"
    briefs = [day for day, out in service.preview(TUESDAY, 15) if out.text.startswith("Dziś o 17:00")]
    assert briefs == [TUESDAY, TUESDAY + timedelta(days=7), TUESDAY + timedelta(days=14)]


def test_reminders_off_leaves_only_coordinator_messages(service):
    days = [TUESDAY + timedelta(days=n) for n in range(45)]
    assert any(out.to != "Damian" for day in days for out in service.daily(day))  # domyślnie są włączone
    service.cfg.schedule.daily_digest = None
    service.cfg.schedule.weekly_overview = None
    assert all(out.to == "Damian" for day in days for out in service.daily(day) + service.overview(day))


def test_planned_live_switch(service):
    service.cfg.live_from = datetime(2026, 12, 1, 8, 30)
    service._now = fixed(TUESDAY, hour=8)
    assert service.live_planned() is not None and not service.live_pending()
    assert service.planned_live() == [] and service.mode == "shadow"

    service._now = fixed(TUESDAY, hour=9)
    batch = service.planned_live()
    assert service.mode == "live"
    lists = [out for out in batch if out.to != "Damian"]
    assert lists and all(out.text.startswith(f"Cześć {out.to}! Męczydupek zaczyna przypominać.") for out in lists)
    assert batch[-1].to == "Damian" and "Tryb live od 01/12/2026 08:30" in batch[-1].text
    assert service.planned_live() == [] and service.live_planned() is None  # tylko raz

    service.set_mode("shadow")
    assert service.planned_live() == [] and service.mode == "shadow"  # ręczna zmiana zostaje


def test_planned_live_when_already_live(service):
    service.cfg.live_from = datetime(2026, 12, 1, 8, 30)
    service.set_mode("live")
    assert service.planned_live() == []
    assert service.live_planned() is None
