"""Dni robocze: pon.–pt. bez świąt (domyślnie Polska – od 2025 r. także 24/12; inny kraj: schedule.holidays_country)."""

from __future__ import annotations

import calendar
from datetime import date, timedelta

import holidays


class WorkCalendar:
    def __init__(self, country: str = "PL") -> None:
        self._holidays = holidays.country_holidays(country.upper())

    def is_workday(self, day: date) -> bool:
        return day.weekday() < 5 and day not in self._holidays

    def on_or_after(self, day: date) -> date:
        while not self.is_workday(day):
            day += timedelta(days=1)
        return day

    def on_or_before(self, day: date) -> date:
        while not self.is_workday(day):
            day -= timedelta(days=1)
        return day

    def next_workday(self, day: date, count: int = 1) -> date:
        """count-ty dzień roboczy po `day`."""
        for _ in range(count):
            day = self.on_or_after(day + timedelta(days=1))
        return day

    def prev_workday(self, day: date, count: int = 1) -> date:
        """count-ty dzień roboczy przed `day`."""
        for _ in range(count):
            day = self.on_or_before(day - timedelta(days=1))
        return day

    def workdays_between(self, after: date, until: date) -> int:
        """Liczba dni roboczych w przedziale (after, until]."""
        count = 0
        day = after + timedelta(days=1)
        while day <= until:
            count += self.is_workday(day)
            day += timedelta(days=1)
        return count

    def first_workday_of_month(self, year: int, month: int) -> date:
        return self.on_or_after(date(year, month, 1))

    def month_bounds(self, day: date) -> tuple[date, date]:
        last = calendar.monthrange(day.year, day.month)[1]
        return date(day.year, day.month, 1), date(day.year, day.month, last)

    def week_bounds(self, day: date) -> tuple[date, date]:
        monday = day - timedelta(days=day.weekday())
        return monday, monday + timedelta(days=6)

    def is_first_workday_of_week(self, day: date) -> bool:
        monday, _ = self.week_bounds(day)
        return self.is_workday(day) and self.on_or_after(monday) == day

    def is_last_workday_of_week(self, day: date) -> bool:
        _, sunday = self.week_bounds(day)
        return self.is_workday(day) and self.on_or_before(sunday) == day
