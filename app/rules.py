"""Reguły przypomnień i eskalacji (docs/pl/04, rozdz. 3). Czyste funkcje – bez Discorda i Jiry."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta

from .calendar_pl import WorkCalendar
from .config import Config
from .model import Item
from .people import QUIET_LABEL, People


@dataclass(frozen=True)
class Reminder:
    item: Item
    kind: str  # due | starts | overdue | decision | decision_overdue | monthly_own | monthly_support
    level: int = 1
    days_overdue: int = 0


@dataclass
class Digest:
    person: str
    overdue: list[Reminder] = field(default_factory=list)
    due: list[Reminder] = field(default_factory=list)
    starting: list[Reminder] = field(default_factory=list)
    decisions: list[Reminder] = field(default_factory=list)
    monthly: list[Reminder] = field(default_factory=list)

    @property
    def empty(self) -> bool:
        return not (self.overdue or self.due or self.starting or self.decisions or self.monthly)


@dataclass(frozen=True)
class Escalation:
    key: str  # klucz deduplikacji (raz na element, termin i adresata)
    target: str
    item: Item
    kind: str  # leader | coordinator | blocked
    days_overdue: int
    responsible: tuple[str, ...]


def _sort_key(reminder: Reminder) -> tuple:
    return (reminder.item.due or date.max, reminder.item.ref)


class Rules:
    def __init__(self, cfg: Config, people: People, calendar: WorkCalendar):
        self.cfg = cfg
        self.people = people
        self.calendar = calendar

    # --- które elementy biorą udział ------------------------------------

    def in_variant(self, item: Item) -> bool:
        return not (self.cfg.variant == "podstawowy" and "przedluzenie" in item.labels)

    def quiet(self, item: Item) -> bool:
        """Etykieta „przypomnij-raz”: poza przypomnieniami i przeglądami."""
        return QUIET_LABEL in item.labels

    def open_task(self, item: Item) -> bool:
        return (
            item.kind == "task" and not item.done and item.status != "ideas"
            and self.in_variant(item) and not self.quiet(item)
        )

    def open_decision(self, item: Item) -> bool:
        return item.kind == "decision" and not item.done and self.in_variant(item) and not self.quiet(item)

    # --- jedno przypomnienie -------------------------------------------------

    def one_time_day(self, due: date) -> date:
        """Pierwszy dzień roboczy miesiąca poprzedzającego miesiąc terminu."""
        previous = due.replace(day=1) - timedelta(days=1)
        return self.calendar.first_workday_of_month(previous.year, previous.month)

    def one_time(self, today: date, items: dict[str, Item]) -> list[Item]:
        """Ciche zadania, dla których nadszedł dzień jedynego przypomnienia."""
        if not self.calendar.is_workday(today):
            return []
        found = [
            i for i in items.values()
            if self.quiet(i) and i.kind in ("task", "decision") and not i.done and self.in_variant(i)
            and i.due and today >= self.one_time_day(i.due)
        ]
        return sorted(found, key=lambda i: (i.due, i.ref))

    # --- dni przypomnień --------------------------------------------------

    def due_reminder_days(self, due: date) -> set[date]:
        """„Przed terminem” w dzień wolny → poprzedni dzień roboczy."""
        days = {self.calendar.on_or_before(due - timedelta(days=n)) for n in self.cfg.reminders.task_before_due_days}
        for n in self.cfg.reminders.task_before_due_workdays:
            days.add(self.calendar.on_or_before(due) if n == 0 else self.calendar.prev_workday(due, n))
        return days

    def start_reminder_days(self, start: date) -> set[date]:
        effective = self.calendar.on_or_after(start)
        return {self.calendar.prev_workday(effective, n) for n in self.cfg.reminders.task_before_start_workdays}

    def decision_reminder_days(self, due: date) -> set[date]:
        days = {self.calendar.on_or_before(due - timedelta(days=n)) for n in self.cfg.reminders.decision_before_days}
        days |= {self.calendar.prev_workday(due, n) for n in self.cfg.reminders.decision_before_workdays}
        return days

    def overdue_workdays(self, due: date, today: date) -> int:
        """Dni robocze od terminu (1 = pierwszy dzień roboczy po terminie)."""
        return self.calendar.workdays_between(due, today) if today > due else 0

    def gets_reminders(self, name: str) -> bool:
        """Koordynacja nie dostaje przypomnień ani eskalacji (chyba że włączone w configu)."""
        return not self.people.is_coordinator(name) or self.cfg.coordinator_messages.reminders

    # --- wiadomości dla osób ---------------------------------------------

    def digests(self, today: date, items: dict[str, Item]) -> dict[str, Digest]:
        result: dict[str, Digest] = {}
        if not self.calendar.is_workday(today):
            return result

        def digest(name: str) -> Digest:
            return result.setdefault(name, Digest(name))

        monthly = today == self.calendar.first_workday_of_month(today.year, today.month)
        month_start, month_end = self.calendar.month_bounds(today)
        weekly = self.calendar.is_first_workday_of_week(today)
        leader_after = self.cfg.reminders.overdue_leader_after_workdays

        for item in items.values():
            if self.open_task(item):
                responsible = self.people.responsible(item, items)
                if item.due and today > item.due:
                    days = self.overdue_workdays(item.due, today)
                    # Zablokowane nie eskaluje do osoby (trafia do lidera i koordynacji).
                    if days >= 1 and item.status != "blocked":
                        level = 2 if days >= leader_after else 1
                        for name in responsible:
                            digest(name).overdue.append(Reminder(item, "overdue", level, days))
                elif item.due and today in self.due_reminder_days(item.due):
                    for name in responsible:
                        digest(name).due.append(Reminder(item, "due"))
                if item.start and today in self.start_reminder_days(item.start):
                    for name in responsible:
                        digest(name).starting.append(Reminder(item, "starts"))
                if monthly and item.start and item.due and item.start <= month_end and item.due >= month_start:
                    for name in responsible:
                        digest(name).monthly.append(Reminder(item, "monthly_own"))
                    for name in set(self.people.support(item)) - set(responsible):
                        digest(name).monthly.append(Reminder(item, "monthly_support"))
            elif self.open_decision(item) and item.due:
                if today > item.due:
                    if not weekly:
                        continue
                    reminder = Reminder(item, "decision_overdue", 1, self.overdue_workdays(item.due, today))
                elif today in self.decision_reminder_days(item.due):
                    reminder = Reminder(item, "decision")
                else:
                    continue
                for name in self.people.decision_people(item, items):
                    digest(name).decisions.append(reminder)

        result = {name: entry for name, entry in result.items() if self.gets_reminders(name)}
        for entry in result.values():
            for bucket in (entry.overdue, entry.due, entry.starting, entry.decisions, entry.monthly):
                bucket.sort(key=_sort_key)
        return result

    # --- eskalacje ---------------------------------------------------------

    def escalations(self, today: date, items: dict[str, Item]) -> list[Escalation]:
        result: list[Escalation] = []
        if not self.calendar.is_workday(today):
            return result
        leader_after = self.cfg.reminders.overdue_leader_after_workdays
        coordinator_after = self.cfg.reminders.overdue_coordinator_after_workdays
        coordinator = self.people.coordinator
        for item in items.values():
            if not (self.open_task(item) and item.due and today > item.due):
                continue
            days = self.overdue_workdays(item.due, today)
            if days < leader_after:
                continue
            responsible = tuple(self.people.responsible(item, items))
            target = self.people.escalation_target(item, items)
            due = item.due.isoformat()
            if item.status == "blocked":
                for who in dict.fromkeys([target, coordinator]):
                    result.append(Escalation(f"blok:{item.key}:{due}:{who}", who, item, "blocked", days, responsible))
                continue
            result.append(Escalation(f"lider:{item.key}:{due}", target, item, "leader", days, responsible))
            if days >= coordinator_after:
                result.append(Escalation(f"koord:{item.key}:{due}", coordinator, item, "coordinator", days, responsible))
        result = [e for e in result if self.gets_reminders(e.target)]
        result.sort(key=lambda e: (e.item.due or date.max, e.item.ref, e.kind))
        return result
