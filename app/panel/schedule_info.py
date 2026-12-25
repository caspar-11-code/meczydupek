"""Najbliższe wysyłki według config – po ludzku, dla ekranów Harmonogram i Przegląd (bez łączenia z botem).

Te same zasady co app.service i app.scheduler: tylko dni robocze i tylko w oknie wysyłki; przegląd tygodnia
w dzień wolny → następny roboczy, podsumowanie → poprzedni roboczy, brief w dzień wolny – bez briefu.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from ..calendar_pl import WorkCalendar
from ..config import Config, parse_time, parse_weekly

KINDS = ("daily", "overview", "brief", "summary", "changes")


@dataclass(frozen=True)
class Upcoming:
    kind: str
    when: datetime | None  # None = wyłączone albo nigdy (poza oknem wysyłki)
    outside_window: bool = False


def _occurs(cfg: Config, kind: str, day: date, calendar: WorkCalendar) -> time | None:
    schedule = cfg.schedule
    if not calendar.is_workday(day):
        return None
    monday, _ = calendar.week_bounds(day)
    if kind == "daily":
        return schedule.daily_time if schedule.daily_digest else None
    if kind == "changes":
        return parse_time(schedule.plan_changes_report) if cfg.coordinator_messages.team_reports else None
    if kind == "overview":
        if not schedule.weekly_overview:
            return None
        weekday, at = parse_weekly(schedule.weekly_overview)
        return at if day == calendar.on_or_after(monday + timedelta(days=weekday)) else None
    if kind == "summary":
        weekday, at = parse_weekly(schedule.weekly_summary)
        return at if day == calendar.on_or_before(monday + timedelta(days=weekday)) else None
    if kind == "brief":
        if not schedule.team_meeting:
            return None
        weekday, _ = parse_weekly(schedule.team_meeting)
        return schedule.brief_time if day.weekday() == weekday else None
    raise ValueError(kind)


def configured(cfg: Config, kind: str) -> bool:
    schedule = cfg.schedule
    return {
        "daily": bool(schedule.daily_digest),
        "overview": bool(schedule.weekly_overview),
        "brief": bool(schedule.team_meeting),
        "summary": True,
        "changes": cfg.coordinator_messages.team_reports,
    }[kind]


def next_run(cfg: Config, kind: str, now: datetime, calendar: WorkCalendar, horizon: int = 60) -> Upcoming:
    if not configured(cfg, kind):
        return Upcoming(kind, None)
    start, end = cfg.schedule.hours
    outside = False
    for offset in range(horizon):
        day = now.date() + timedelta(days=offset)
        at = _occurs(cfg, kind, day, calendar)
        if at is None:
            continue
        if not start <= at <= end:
            outside = True  # bot pomija zadania poza oknem wysyłki
            continue
        when = datetime.combine(day, at, now.tzinfo)
        if when > now:
            return Upcoming(kind, when)
    return Upcoming(kind, None, outside)


def upcoming(cfg: Config, now: datetime, calendar: WorkCalendar) -> list[Upcoming]:
    runs = [next_run(cfg, kind, now, calendar) for kind in KINDS]
    return sorted(runs, key=lambda u: (u.when is None, u.when or now))
