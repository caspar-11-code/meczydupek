"""Łączy dane z Jiry z regułami: co, komu i kiedy wysłać. Bez zależności od Discorda."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Callable
from zoneinfo import ZoneInfo

from .adf import adf_to_text
from .calendar_pl import WorkCalendar
from .config import ROOT, Config, parse_weekly
from .content_filter import is_forbidden
from .discovery import Schema
from .messages import Formatter, escape, fmt_date, fmt_month, in_days, shorten, workdays
from .model import Item, build_items, issue_fields, parse_plan_id
from .people import People
from .plan import Plan
from .reports import Reports, code_name
from .rules import Digest, Escalation, Rules
from .store import Store

log = logging.getLogger(__name__)

CHANNEL = "#kanał"
OMITTED = "• (pominięto pozycję – zobacz w Jirze)"


def sanitize(text: str) -> str:
    """Bezpiecznik zasad treści: linia o pieniądzach albo godzinach pracy nie wychodzi z bota."""
    lines = [OMITTED if is_forbidden(line) else line for line in text.split("\n")]
    return "\n".join(lines)


@dataclass
class Outgoing:
    to: str  # imię osoby albo CHANNEL
    text: str
    keys: tuple[str, ...] = ()  # oznaczane jako wysłane po udanym dostarczeniu
    after: Callable[[], None] | None = field(default=None, repr=False)


class Service:
    def __init__(
        self,
        cfg: Config,
        plan: Plan,
        store: Store,
        calendar: WorkCalendar | None = None,
        *,
        client: Any = None,
        schema: Schema | None = None,
        items: dict[str, Item] | None = None,
        now: Callable[[], datetime] | None = None,
    ):
        self.cfg = cfg
        self.plan = plan
        self.store = store
        self.client = client
        self.schema = schema
        self.tz = ZoneInfo(cfg.timezone)
        self._now = now
        self.calendar = calendar or WorkCalendar()
        self.people = People(cfg, plan)
        self.rules = Rules(cfg, self.people, self.calendar)
        self.fmt = Formatter(cfg.jira.site)
        self.reports = Reports(self.rules, plan, self.fmt)
        self.items: dict[str, Item] = items if items is not None else (store.load_items("last") or {})
        # Etap AI: opcjonalny komentarz do piątkowego podsumowania.
        self.commentator: Callable[[str], str | None] | None = None

    def now(self) -> datetime:
        return self._now() if self._now else datetime.now(self.tz)

    def today(self) -> date:
        return self.now().date()

    # --- tryb ----------------------------------------------------------------

    @property
    def mode(self) -> str:
        return self.store.get("mode") or self.cfg.mode

    def set_mode(self, mode: str) -> None:
        if mode not in ("shadow", "live"):
            raise ValueError("tryb: shadow albo live")
        self.store.set("mode", mode)

    def route(self, out: Outgoing) -> list[tuple[str, str]]:
        """W trybie shadow wszystko trafia tylko do koordynacji z dopiskiem „[do: …]”."""
        text = sanitize(out.text)
        if self.mode == "shadow":
            label = "kanał" if out.to == CHANNEL else out.to
            return [(self.people.coordinator, f"[do: {label}] {text}")]
        return [(out.to, text)]

    def _key(self, key: str) -> str:
        return f"{self.mode}:{key}"

    def already_sent(self, key: str) -> bool:
        return self.store.was_sent(self._key(key))

    def mark_delivered(self, out: Outgoing, day: date) -> None:
        for key in out.keys:
            self.store.mark_sent(self._key(key), day)
        if out.after:
            out.after()

    # --- odczyt z Jiry --------------------------------------------------------

    def _require_jira(self) -> tuple[Any, Schema]:
        if self.client is None or self.schema is None:
            raise RuntimeError("Brak połączenia z Jirą")
        return self.client, self.schema

    def sync(self) -> int:
        client, schema = self._require_jira()
        jql = f'project = "{schema.project_key}" ORDER BY created ASC'
        items = build_items(client.search(jql, issue_fields(schema)), schema)
        first = self.store.get("first_sync") is None
        self.items = items
        self.store.save_items("last", items)
        if first:
            # Stan wyjściowy: bez raportu zmian i bez „zrobione w tym tygodniu” po imporcie.
            self.store.save_items("report", items)
            self.store.set_json("baseline_done", [k for k, i in items.items() if i.done or i.kind == "idea"])
            self.store.set("first_sync", self.now().isoformat(timespec="seconds"))
        self.store.set("last_sync", self.now().isoformat(timespec="seconds"))
        return len(items)

    def refresh(self, key: str) -> Item:
        client, schema = self._require_jira()
        raw = client.get_issue(key, issue_fields(schema))
        merged = build_items([raw], schema)[raw["key"]]
        if merged.kind == "subtask":
            parent = self.items.get(merged.parent_key or "")
            if parent and parent.plan_id:
                merged.plan_id = parse_plan_id(merged.summary, "subtask", parent.plan_id)
        # Kopia zamiast zmiany w miejscu: inne wątki mogą właśnie przeglądać słownik.
        self.items = {**self.items, merged.key: merged}
        self.store.save_items("last", self.items)
        return merged

    def block_reason(self, item: Item) -> str:
        if self.client is None:
            return ""
        try:
            comment = self.client.last_comment(item.key)
        except Exception:  # komentarz jest dodatkiem – raport ma wyjść także bez niego
            log.warning("Nie udało się odczytać komentarza %s", item.key)
            return ""
        text = adf_to_text((comment or {}).get("body"))
        return "" if is_forbidden(text) else shorten(text, 300)

    def baseline_done(self) -> set[str]:
        return set(self.store.get_json("baseline_done", []))

    # --- wiadomość dzienna (jedna na osobę) -----------------------------------

    def daily(self, today: date) -> list[Outgoing]:
        if not self.calendar.is_workday(today):
            return []
        if not self.cfg.schedule.daily_digest:
            # Przypominajki wyłączone: zespół sprawdza /moje, zostają tylko przypomnienia dla koordynacji.
            return self.one_time_reminders(today)
        digests = self.rules.digests(today, self.items)
        escalations = [e for e in self.rules.escalations(today, self.items) if not self.already_sent(e.key)]
        result = []
        for person in sorted(set(digests) | {e.target for e in escalations}):
            key = f"digest:{person}:{today.isoformat()}"
            if self.already_sent(key) or self.store.on_vacation(person, today):
                continue  # eskalacje na czas urlopu czekają (nie są oznaczane jako wysłane)
            digest = digests.get(person)
            mine = [e for e in escalations if e.target == person]
            if (digest is None or digest.empty) and not mine:
                continue
            text = self.render_daily(person, digest or Digest(person), mine, today)
            result.append(Outgoing(person, text, (key, *(e.key for e in mine))))
        return result + self.one_time_reminders(today)

    def one_time_reminders(self, today: date) -> list[Outgoing]:
        """Jedno przypomnienie (tylko dla koordynacji) o zadaniu z etykietą „przypomnij-raz”."""
        result = []
        for item in self.rules.one_time(today, self.items):
            key = f"raz:{item.key}"
            # „Raz” znaczy raz – także po przełączeniu trybu shadow → live.
            if self.store.was_sent(f"shadow:{key}") or self.store.was_sent(f"live:{key}"):
                continue
            text = (
                f"Jednorazowe przypomnienie: {self.fmt.label(item)} – termin {fmt_date(item.due)}. "
                "Więcej o tym nie przypomnę."
            )
            result.append(Outgoing(self.people.coordinator, text, (key,)))
        return result

    def render_daily(self, person: str, digest: Digest, escalations: list[Escalation], today: date) -> str:
        level2 = any(r.level >= 2 for r in digest.overdue)
        if level2:
            lines = [f"Męczydupek nie odpuszcza 🙂 {person}, stan na {fmt_date(today)}:"]
        else:
            lines = [f"Cześć {person}! Przypominajka od Męczydupka na {fmt_date(today)}:"]
        if digest.overdue:
            lines.append("**Po terminie:**")
            for r in digest.overdue:
                lines.append(
                    f"• {self.fmt.label(r.item)} – termin {fmt_date(r.item.due)}, "
                    f"to już {workdays(r.days_overdue)} po terminie"
                )
        if digest.due:
            lines.append("**Terminy:**")
            lines += [f"• {self.fmt.label(r.item)} – termin {fmt_date(r.item.due)} ({in_days(r.item.due, today)})" for r in digest.due]
        if digest.starting:
            lines.append("**Startują:**")
            lines += [f"• {self.fmt.label(r.item)} – start {fmt_date(r.item.start)}" for r in digest.starting]
        if digest.decisions:
            lines.append("**Decyzje:**")
            for r in digest.decisions:
                when = "termin minął" if r.kind == "decision_overdue" else "termin"
                lines.append(f"• {self.fmt.label(r.item)} – {when} {fmt_date(r.item.due)}")
        if digest.monthly:
            lines.append(f"**Aktywne w {fmt_month(today)}:**")
            for r in digest.monthly:
                role = "odpowiadasz" if r.kind == "monthly_own" else "wspierasz"
                lines.append(f"• {role}: {self.fmt.label(r.item, 70)} (do {fmt_date(r.item.due)})")
        if escalations:
            heading = "koordynacji" if self.people.is_coordinator(person) else "lidera"
            lines.append(f"**Info dla {heading}:**")
            lines += [self.render_escalation(e) for e in escalations]
        action_items = [r.item for r in digest.overdue] or [r.item for r in digest.due]
        if action_items:
            ref = action_items[0].ref
            lines.append(f"Gotowe? /zrobione {ref} · Coś blokuje? /blokada {ref} <opis>")
            if level2:
                lines.append(f"Inny termin? /przesun {ref} <MM/RRRR> <powód>")
            lines.append("Komendy wpisuj na kanale bota – odpowiedzi widzisz tylko Ty.")
        return "\n".join(lines)

    def render_escalation(self, esc: Escalation) -> str:
        item = esc.item
        code = code_name(self.people.code_of(item, self.items))
        who = ", ".join(esc.responsible) or "–"
        if esc.kind == "blocked":
            line = f"• {code}: {self.fmt.label(item, 70)} ({who}) – zablokowane, {workdays(esc.days_overdue)} po terminie."
            reason = self.block_reason(item)
            if reason:
                line += f" Opis blokady: „{escape(reason)}”"
            return line
        status = {"todo": "bez zmiany statusu", "in_progress": "status: W toku"}.get(item.status, "status bez zmian")
        return f"• {code}: {self.fmt.label(item, 70)} ({who}) – {workdays(esc.days_overdue)} po terminie, {status}."

    # --- kanał i raporty ------------------------------------------------------

    def overview_day(self, today: date) -> date:
        """Dzień przeglądu w tygodniu `today` (wolny → następny roboczy)."""
        monday, _ = self.calendar.week_bounds(today)
        weekday, _ = parse_weekly(self.cfg.schedule.weekly_overview)
        return self.calendar.on_or_after(monday + timedelta(days=weekday))

    def summary_day(self, today: date) -> date:
        """Dzień podsumowania w tygodniu `today` (wolny → poprzedni roboczy)."""
        monday, _ = self.calendar.week_bounds(today)
        weekday, _ = parse_weekly(self.cfg.schedule.weekly_summary)
        return self.calendar.on_or_before(monday + timedelta(days=weekday))

    def overview(self, today: date) -> list[Outgoing]:
        if not self.cfg.schedule.weekly_overview or today != self.overview_day(today):
            return []
        monday, _ = self.calendar.week_bounds(today)
        key = f"overview:{monday.isoformat()}"
        if self.already_sent(key):
            return []
        return [Outgoing(CHANNEL, self.reports.weekly_overview(today, self.items), (key,))]

    def brief(self, today: date) -> list[Outgoing]:
        """Krótki brief na kanał przed cotygodniowym spotkaniem zespołu (schedule.team_meeting).

        Dzień wolny → bez briefu (spotkanie zwykle wtedy nie odbywa się); po rozpoczęciu spotkania już nie wysyła.
        """
        setting = self.cfg.schedule.team_meeting
        if not setting or not self.calendar.is_workday(today):
            return []
        weekday, meeting = parse_weekly(setting)
        if today.weekday() != weekday or (today == self.today() and self.now().time() >= meeting):
            return []
        key = f"brief:{today.isoformat()}"
        if self.already_sent(key):
            return []
        return [Outgoing(CHANNEL, self.reports.meeting_brief(today, meeting, self.items, self.baseline_done()), (key,))]

    def export_path(self, today: date) -> Path:
        base = Path(self.cfg.exports.path)
        if not base.is_absolute():
            base = ROOT / base
        return base / f"plan_{today.isoformat()}.xlsx"

    def summary(self, today: date, *, export: bool = True) -> list[Outgoing]:
        if today != self.summary_day(today):
            return []
        monday, _ = self.calendar.week_bounds(today)
        key = f"summary:{monday.isoformat()}"
        if self.already_sent(key):
            return []
        if export and self.cfg.exports.weekly_xlsx and self.items:
            try:
                self.reports.export_xlsx(self.export_path(today), self.items)
            except OSError:
                log.exception("Nie udało się zapisać kopii planu XLSX")
        blocked = {k: self.block_reason(i) for k, i in self.items.items() if i.status == "blocked"}
        public, private = self.reports.weekly_summary(today, self.items, self.baseline_done(), blocked)
        comment = self.commentator(public) if self.commentator else None
        if comment:
            public = f"{public}\n{comment}"
        result = [Outgoing(CHANNEL, public, (key,))]
        if self.cfg.coordinator_messages.team_reports:
            result.append(Outgoing(self.people.coordinator, private, (f"{key}:koordynacja",)))
        return result

    def changes(self, today: date) -> list[Outgoing]:
        """Raport zmian w planie – tylko dla koordynacji i tylko gdy coś się zmieniło."""
        if not self.calendar.is_workday(today) or not self.cfg.coordinator_messages.team_reports:
            return []
        key = f"changes:{today.isoformat()}"
        if self.already_sent(key):
            return []
        current = dict(self.items)
        previous = self.store.load_items("report")
        if previous is None:
            self.store.save_items("report", current)
            return []
        lines = self.reports.changes(previous, current)
        if not lines:
            return []

        def remember() -> None:
            self.store.save_items("report", current)
            self.store.set_json("last_changes", self.reports.changes(previous, current, public=True))

        since = self.store.get("report_date") or "poprzedniego raportu"
        text = "\n".join([f"Zmiany w planie od {since}:", *lines])
        return [Outgoing(self.people.coordinator, text, (key,), lambda: (remember(), self.store.set("report_date", fmt_date(today))))]

    def announcement(self) -> str | None:
        """Skrót ostatnich zmian w planie na kanał (/mdk-oglos)."""
        lines = self.store.get_json("last_changes", [])
        if not lines:
            return None
        shown = lines[:25]
        if len(lines) > 25:
            shown.append(f"…i jeszcze {len(lines) - 25} – szczegóły w Jirze.")
        return "\n".join(["Ostatnie zmiany w planie:", *shown])

    def token_reminder(self, today: date) -> list[Outgoing]:
        expires = self.cfg.jira.token_expires
        if not expires or not self.calendar.is_workday(today):
            return []
        for days in sorted(self.cfg.reminders.token_expiry_days):
            when = self.calendar.on_or_before(expires - timedelta(days=days))
            key = f"token:{expires.isoformat()}:{days}"
            if when <= today <= expires and not self.already_sent(key):
                text = (
                    f"Token Jiry konta „Męczydupek” wygasa {fmt_date(expires)} (za {(expires - today).days} dni). "
                    "Nowy token → .env na serwerze → restart bota."
                )
                return [Outgoing(self.people.coordinator, text, (key,))]
        return []

    def launch(self, today: date) -> list[Outgoing]:
        """Przy przejściu na tryb live – jednorazowo lista aktywnych zadań i otwartych decyzji."""
        result = []
        for person in self.cfg.people:
            key = f"launch:{person}"
            if self.already_sent(key) or not self.rules.gets_reminders(person):
                continue
            tasks = [i for i in self.items.values() if self.rules.open_task(i) and person in self.people.responsible(i, self.items)]
            decisions = [
                i for i in self.items.values()
                if self.rules.open_decision(i) and person in self.people.decision_people(i, self.items)
            ]
            if not tasks and not decisions:
                continue
            order = lambda i: (i.due or date.max, i.ref)  # noqa: E731
            lines = [f"Cześć {person}! Męczydupek zaczyna przypominać. Twoje otwarte pozycje:"]
            if tasks:
                lines.append("**Zadania:**")
                lines += [f"• {self.fmt.label(i, 70)} – {fmt_date(i.start)}–{fmt_date(i.due)}" for i in sorted(tasks, key=order)]
            if decisions:
                lines.append("**Decyzje:**")
                lines += [
                    f"• {self.fmt.label(i, 70)} – " + (f"termin {fmt_date(i.due)}" if i.due else "bez terminu")
                    for i in sorted(decisions, key=order)
                ]
            lines.append("Lista komend: /pomoc")
            # Najwyżej jedna wiadomość dziennie: w dniu startu zastępuje zwykłą przypominajkę.
            result.append(Outgoing(person, "\n".join(lines), (key, f"digest:{person}:{today.isoformat()}")))
        return result

    # --- zaplanowane przejście na tryb live --------------------------------------

    def live_from(self) -> datetime | None:
        when = self.cfg.live_from
        if when is None:
            return None
        return when if when.tzinfo else when.replace(tzinfo=self.tz)

    def _live_marker(self, when: datetime) -> str:
        return f"live_from:{when:%Y-%m-%dT%H:%M}"

    def live_planned(self) -> datetime | None:
        """Czas zaplanowanego przejścia na live – dopóki się nie odbyło."""
        when = self.live_from()
        if when is None or self.store.get(self._live_marker(when)):
            return None
        return when

    def live_pending(self) -> bool:
        when = self.live_planned()
        return when is not None and self.now() >= when

    def planned_live(self) -> list[Outgoing]:
        """Przejście na live o czasie z config (live_from) – raz, z tym samym skutkiem co /mdk-tryb live.

        Późniejsza ręczna zmiana trybu (np. /mdk-tryb shadow) nie jest cofana.
        """
        if not self.live_pending():
            return []
        when = self.live_from()
        assert when is not None
        self.store.set(self._live_marker(when), self.now().isoformat(timespec="seconds"))
        if self.mode == "live":
            return []
        self.set_mode("live")
        batch = self.launch(self.today())
        note = (
            f"Tryb live od {fmt_date(when.date())} {when:%H:%M} (zaplanowany w config). "
            f"Wysłane jednorazowe listy zadań: {len(batch)}. Powrót do trybu próbnego: /mdk-tryb shadow."
        )
        return batch + [Outgoing(self.people.coordinator, note)]

    # --- podgląd --------------------------------------------------------------

    def preview(self, start: date, days: int) -> list[tuple[date, Outgoing]]:
        """Co bot wyśle w kolejnych dniach – bez wysyłania i bez zmiany stanu."""
        clone = Service(
            self.cfg, self.plan, self.store.clone_in_memory(), self.calendar,
            client=self.client, schema=self.schema, items=self.items, now=self._now,
        )
        result: list[tuple[date, Outgoing]] = []
        for offset in range(days):
            day = start + timedelta(days=offset)
            batch = (
                clone.overview(day) + clone.daily(day) + clone.brief(day)
                + clone.summary(day, export=False) + clone.token_reminder(day)
            )
            for out in batch:
                clone.mark_delivered(out, day)
                result.append((day, out))
        return result
