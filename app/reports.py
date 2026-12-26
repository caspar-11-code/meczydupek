"""Podsumowania, raport zmian w planie i kopia planu do raportów (XLSX)."""

from __future__ import annotations

import os
from collections import Counter
from datetime import date, time, timedelta
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter

from .i18n import N_, TrDict, tr
from .messages import KIND_NAMES, STATUS_NAMES, Formatter, escape, fmt_date, plural, shorten
from .model import Item, epic_code
from .plan import Plan
from .rules import Rules

CODE_ORDER = ["R1", "R2", "R3", "R4", "R5", "R6", "R7", "P8", "P9", "ORG", "PR", "DEC"]
CODE_NAMES = TrDict({"P8": N_("Pkt 8"), "P9": N_("Pkt 9"), "DEC": N_("Ustalenia")})


def code_name(code: str | None) -> str:
    return CODE_NAMES[code] if code in CODE_NAMES else (code or tr("inne"))


def _order(item: Item) -> tuple:
    return (item.due or date.max, item.ref)


class Reports:
    def __init__(self, rules: Rules, plan: Plan, fmt: Formatter):
        self.rules = rules
        self.people = rules.people
        self.cfg = rules.cfg
        self.calendar = rules.calendar
        self.plan = plan
        self.fmt = fmt

    # --- pomocnicze -------------------------------------------------------

    def _who(self, item: Item, items: dict[str, Item]) -> str:
        if item.kind == "decision":
            names = self.people.decision_people(item, items)
        else:
            names = self.people.responsible(item, items)
        return self.people.public_names(names)

    def _compact(self, selected: list[Item], items: dict[str, Item]) -> str:
        return ", ".join(f"{self.fmt.ref(i)} ({self._who(i, items)})" for i in sorted(selected, key=_order))

    def _lines(self, selected: list[Item], items: dict[str, Item], date_label: str = "") -> list[str]:
        lines = []
        for item in sorted(selected, key=_order):
            line = f"• {self.fmt.label(item, 70)} – {self._who(item, items)}"
            if date_label == "due" and item.due:
                line += tr(", termin {date}").format(date=fmt_date(item.due))
            lines.append(line)
        return lines

    def _tasks(self, items: dict[str, Item]) -> list[Item]:
        return [i for i in items.values() if i.kind == "task" and self.rules.in_variant(i)]

    def overdue_tasks(self, today: date, items: dict[str, Item]) -> list[Item]:
        return [i for i in self._tasks(items) if self.rules.open_task(i) and i.due and i.due < today]

    def overdue_counts(self, today: date, items: dict[str, Item]) -> str:
        counts = Counter(self.people.code_of(i, items) for i in self.overdue_tasks(today, items))
        if not counts:
            return "0"
        order = {code: n for n, code in enumerate(CODE_ORDER)}
        return ", ".join(f"{code_name(c)}: {n}" for c, n in sorted(counts.items(), key=lambda x: order.get(x[0], 99)))

    def _open_decisions_until(self, start: date, end: date, items: dict[str, Item]) -> list[Item]:
        return [i for i in items.values() if self.rules.open_decision(i) and i.due and start <= i.due <= end]

    def milestones_ahead(self, today: date, count: int = 2) -> list[str]:
        upcoming = [m for m in self.plan.milestones(self.cfg.variant) if m.end >= today]
        return [f"{m.label} – {m.name}" for m in upcoming[:count]]

    def stage_line(self, today: date) -> str | None:
        for stage in self.plan.stages(self.cfg.variant):
            if stage.start <= today <= stage.end:
                return tr("Do końca etapu {stage} ({date}): {days} dni.").format(
                    stage=stage.name, date=fmt_date(stage.end), days=(stage.end - today).days
                )
            if today < stage.start:
                return tr("Etap {stage} startuje {date} (za {days} dni).").format(
                    stage=stage.name, date=fmt_date(stage.start), days=(stage.start - today).days
                )
        return None

    # --- przegląd i podsumowania -----------------------------------------

    def weekly_overview(self, today: date, items: dict[str, Item]) -> str:
        monday, _ = self.calendar.week_bounds(today)
        friday = monday + timedelta(days=4)
        sunday = monday + timedelta(days=6)
        month_start, month_end = self.calendar.month_bounds(today)
        open_tasks = [i for i in self._tasks(items) if self.rules.open_task(i)]
        text = [tr("Dzień dobry, {project}! Tydzień {start}–{end}.").format(
            project=self.cfg.jira.project_key, start=monday.strftime("%d/%m"), end=fmt_date(friday)
        )]
        starts_week = [i for i in open_tasks if i.start and monday <= i.start <= sunday]
        ends_week = [i for i in open_tasks if i.due and monday <= i.due <= sunday]
        ends_month = [i for i in open_tasks if i.due and month_start <= i.due <= month_end and i not in ends_week]
        if starts_week:
            text += [tr("**Startują w tym tygodniu:**"), *self._lines(starts_week, items)]
        if ends_week:
            text += [tr("**Kończą się w tym tygodniu:**"), *self._lines(ends_week, items, "due")]
        if ends_month:
            text.append(tr("**Kończy się w tym miesiącu ({date}):** {items}").format(
                date=fmt_date(month_end), items=self._compact(ends_month, items)
            ))
        decisions = self._open_decisions_until(today, today + timedelta(days=14), items)
        if decisions:
            listed = ", ".join(f"{self.fmt.ref(i)} ({fmt_date(i.due)})" for i in sorted(decisions, key=_order))
            text.append(tr("**Decyzje z terminem w ciągu 14 dni:** {items} – szczegóły: /ustalenia").format(items=listed))
        text.append(tr("**Po terminie:** {counts}").format(counts=self.overdue_counts(today, items)))
        ahead = self.milestones_ahead(today)
        if ahead:
            text += [tr("**Najbliższe kamienie:**"), *[f"• {line}" for line in ahead]]
        stage = self.stage_line(today)
        if stage:
            text.append(stage)
        return "\n".join(text)

    def monthly_overview(self, today: date, items: dict[str, Item]) -> str:
        month_start, month_end = self.calendar.month_bounds(today)
        open_tasks = [i for i in self._tasks(items) if self.rules.open_task(i)]
        starts = [i for i in open_tasks if i.start and month_start <= i.start <= month_end]
        ends = [i for i in open_tasks if i.due and month_start <= i.due <= month_end]
        text = [tr("Miesiąc {month}.").format(month=today.strftime("%m/%Y"))]
        text.append(tr("**Startują:** {items}").format(items=self._compact(starts, items) or "–"))
        text.append(tr("**Kończą się:** {items}").format(items=self._compact(ends, items) or "–"))
        decisions = self._open_decisions_until(month_start, month_end, items)
        listed = ", ".join(self.fmt.ref(i) for i in sorted(decisions, key=_order)) or "–"
        text.append(tr("**Decyzje z terminem:** {items}").format(items=listed))
        text.append(tr("**Po terminie:** {counts}").format(counts=self.overdue_counts(today, items)))
        stage = self.stage_line(today)
        if stage:
            text.append(stage)
        return "\n".join(text)

    # --- brief przed spotkaniem zespołu -----------------------------------

    def _brief_refs(self, selected: list[Item], items: dict[str, Item], show: str = "who", limit: int = 4) -> str:
        ordered = sorted(selected, key=_order)
        parts = []
        for item in ordered[:limit]:
            if show == "title":  # decyzje: z tytułem, bo to one są tematem spotkania
                when = tr("termin {date}").format(date=fmt_date(item.due)) if item.due else tr("bez terminu")
                parts.append(f"{self.fmt.label(item, 45)} ({when})")
            elif show == "who":
                parts.append(f"{self.fmt.ref(item)} ({self._who(item, items)})")
            else:
                parts.append(self.fmt.ref(item))
        if len(ordered) > limit:
            parts.append(tr("…i jeszcze {count}").format(count=len(ordered) - limit))
        return ", ".join(parts)

    def meeting_brief(self, today: date, meeting: time, items: dict[str, Item], baseline: set[str]) -> str:
        """Krótki brief na kanał przed spotkaniem: co teraz i co przegadać (horyzont: do następnego spotkania).

        Jak w podsumowaniu tygodnia: zadania po terminie i zablokowane tylko jako liczby, bez nazwisk.
        """
        horizon = today + timedelta(days=7)
        week_ago = today - timedelta(days=7)
        _, month_end = self.calendar.month_bounds(today)
        open_tasks = [i for i in self._tasks(items) if self.rules.open_task(i)]
        in_progress = [i for i in open_tasks if i.status == "in_progress"]
        due_soon = [i for i in open_tasks if i.due and today <= i.due <= horizon]
        due_month = [i for i in open_tasks if i.due and horizon < i.due <= month_end]
        starting = [i for i in open_tasks if i.start and today < i.start <= horizon]
        overdue = self.overdue_tasks(today, items)
        blocked = [i for i in items.values() if i.status == "blocked" and self.rules.in_variant(i)]
        done = [
            i for i in items.values()
            if i.done and not i.obsolete and i.kind in ("task", "subtask", "decision") and i.key not in baseline
            and i.status_changed and week_ago < i.status_changed.date() <= today
        ]
        decisions_until = today + timedelta(days=14)
        decisions = [i for i in items.values() if self.rules.open_decision(i) and i.due and i.due <= decisions_until]
        to_accept = [i for i in self._tasks(items) if "do-akceptacji" in i.labels and not i.done]
        ideas = [
            i for i in items.values()
            if i.kind == "idea" and i.key not in baseline and i.created and week_ago < i.created.date() <= today
        ]

        lines = [tr("Dziś o {time} spotkanie zespołu – krótki brief ({date}):").format(
            time=f"{meeting:%H:%M}", date=fmt_date(today)
        )]
        stage = self.stage_line(today)
        if stage:
            lines.append(f"- {stage}")
        lines.append(tr(
            "- Teraz: w toku {in_progress}, zrobione od ostatniego spotkania {done}, "
            "po terminie {overdue}, zablokowane {blocked}."
        ).format(in_progress=len(in_progress), done=len(done), overdue=len(overdue), blocked=len(blocked)))
        if due_soon:
            lines.append(tr("- Terminy do {date}: {items}").format(date=fmt_date(horizon), items=self._brief_refs(due_soon, items)))
        if due_month:
            count = len(due_month)
            lines.append(tr("- Później w tym miesiącu (do {date}) termin ma {count} {tasks} – swoje: /moje").format(
                date=fmt_date(month_end), count=count, tasks=plural(count, "zadanie", "zadania", "zadań")
            ))
        if starting:
            lines.append(tr("- Startują do {date}: {items}").format(date=fmt_date(horizon), items=self._brief_refs(starting, items)))
        points = []
        if decisions:
            points.append(tr("- Decyzje z terminem do {date}: {items}").format(
                date=fmt_date(decisions_until), items=self._brief_refs(decisions, items, "title")
            ))
        if overdue or blocked:
            points.append(tr("- Zadania po terminie i zablokowane: co przeszkadza, czy potrzebna pomoc albo nowy termin (/przesun)."))
        if to_accept:
            points.append(tr("- Nowe zadania do akceptacji: {items}").format(items=self._brief_refs(to_accept, items, "none")))
        if ideas:
            points.append(tr("- Nowe pomysły z ostatniego tygodnia: {items}").format(items=self._brief_refs(ideas, items, "none")))
        ahead = self.milestones_ahead(today, 1)
        if ahead:
            points.append(tr("- Najbliższy kamień milowy: {milestone}").format(milestone=ahead[0]))
        lines.append(tr("**Do przegadania:**"))
        lines += points or [tr("- Bez pilnych spraw z Jiry – czas na bieżące tematy.")]
        lines.append(tr("Szczegóły: /moje · /ustalenia · /podsumowanie"))
        return "\n".join(lines)

    def closed_this_week(self, today: date, items: dict[str, Item], baseline: set[str]) -> list[Item]:
        """Zamknięte w tym tygodniu: zrobione i nieaktualne razem (rozdziela je Item.obsolete)."""
        monday, _ = self.calendar.week_bounds(today)
        return [
            i for i in items.values()
            if i.done and i.kind in ("task", "subtask", "decision") and i.key not in baseline
            and i.status_changed and monday <= i.status_changed.date() <= today
        ]

    def weekly_summary(
        self,
        today: date,
        items: dict[str, Item],
        baseline: set[str],
        block_reasons: dict[str, str] | None = None,
    ) -> tuple[str, str]:
        """(wiadomość na kanał, raport dla koordynacji)."""
        monday, _ = self.calendar.week_bounds(today)
        next_monday, next_sunday = monday + timedelta(days=7), monday + timedelta(days=13)
        closed = self.closed_this_week(today, items, baseline)
        done = [i for i in closed if not i.obsolete]
        obsolete = [i for i in closed if i.obsolete]
        blocked = [i for i in items.values() if i.status == "blocked" and self.rules.in_variant(i)]
        ideas = [
            i for i in items.values()
            if i.kind == "idea" and i.key not in baseline and i.created and monday <= i.created.date() <= today
        ]
        to_accept = [i for i in self._tasks(items) if "do-akceptacji" in i.labels and not i.done]
        decisions = self._open_decisions_until(next_monday, next_sunday, items)

        public = [tr("Podsumowanie tygodnia {start}–{end}.").format(
            start=monday.strftime("%d/%m"), end=fmt_date(monday + timedelta(days=4))
        )]
        if done:
            public += [tr("**Zrobione:**"), *self._lines(done, items)]
        else:
            public.append(tr("**Zrobione:** –"))
        if obsolete:
            public += [tr("**Nieaktualne (zamknięte, nie zrobione):**"), *self._lines(obsolete, items)]
        public.append(tr("**Po terminie:** {counts}").format(counts=self.overdue_counts(today, items)))
        public.append(tr("**Zablokowane:** {count}").format(count=len(blocked)))
        if ideas:
            public += [tr("**Nowe pomysły:**"), *[f"• {self.fmt.label(i, 70)}" for i in sorted(ideas, key=_order)]]
        if to_accept:
            public += [tr("**Nowe zadania do akceptacji:**"), *[f"• {self.fmt.label(i, 70)}" for i in to_accept]]
        if decisions:
            public += [tr("**Decyzje z terminem w przyszłym tygodniu:**"), *self._lines(decisions, items, "due")]
        public_text = "\n".join(public)

        private = [tr("Raport dla koordynacji."), *public[1:]]
        overdue = self.overdue_tasks(today, items)
        if overdue:
            private.append(tr("**Po terminie – szczegóły:**"))
            for item in sorted(overdue, key=_order):
                days = self.rules.overdue_workdays(item.due, today)
                private.append(tr(
                    "• {item} – {who}, termin {date}, dni robocze po terminie: {days}, status: {status}"
                ).format(
                    item=self.fmt.label(item, 60), who=self._who(item, items), date=fmt_date(item.due),
                    days=days, status=STATUS_NAMES[item.status],
                ))
        if blocked:
            private.append(tr("**Zablokowane – szczegóły:**"))
            for item in sorted(blocked, key=_order):
                reason = (block_reasons or {}).get(item.key)
                line = f"• {self.fmt.label(item, 60)} – {self._who(item, items)}"
                if reason:
                    line += tr(": „{reason}”").format(reason=escape(shorten(reason, 200)))
                private.append(line)
        shift_requests = [i for i in items.values() if "prosba-o-przesuniecie" in i.labels and not i.done]
        if shift_requests:
            private.append(tr("**Prośby o przesunięcie (szczegóły w komentarzu w Jirze):**"))
            private += [
                tr("• {item} – {who}, termin {date}").format(
                    item=self.fmt.label(i, 60), who=self._who(i, items), date=fmt_date(i.due)
                )
                for i in sorted(shift_requests, key=_order)
            ]
        return public_text, "\n".join(private)

    # --- zmiany w planie ----------------------------------------------------

    def changes(
        self, old: dict[str, Item], new: dict[str, Item], *, public: bool = False, rejected: set[str] | None = None
    ) -> list[str]:
        """Zmiany dat, osób, „Wsparcia”, nowe i zamknięte elementy, statusy decyzji.

        rejected = klucze propozycji odrzuconych w panelu (zostają w Jirze, bot ich nie pokazuje)."""

        def person(account_id: str | None) -> str:
            name = self.people.by_jira(account_id)
            if name:
                return self.people.public_name(name) if public else name
            return tr("konto spoza zespołu") if account_id else "–"

        def persons(ids: list[str]) -> str:
            return ", ".join(person(a) for a in ids) or "–"

        lines: list[str] = []
        for key, item in sorted(new.items(), key=lambda kv: _order(kv[1])):
            before = old.get(key)
            label = self.fmt.label(item, 60)
            if before is None:
                lines.append(tr("• Nowe ({kind}): {item}").format(kind=KIND_NAMES.get(item.kind, N_("element")), item=label))
                continue
            ref = self.fmt.ref(item)
            if before.start != item.start:
                lines.append(tr("• {ref}: start {old} → {new}").format(ref=ref, old=fmt_date(before.start), new=fmt_date(item.start)))
            if before.due != item.due:
                lines.append(tr("• {ref}: termin {old} → {new}").format(ref=ref, old=fmt_date(before.due), new=fmt_date(item.due)))
            if before.assignee_id != item.assignee_id:
                lines.append(tr("• {ref}: osoba {old} → {new}").format(
                    ref=ref, old=person(before.assignee_id), new=person(item.assignee_id)
                ))
            if set(before.support_ids) != set(item.support_ids):
                lines.append(tr("• {ref}: wsparcie {old} → {new}").format(
                    ref=ref, old=persons(before.support_ids), new=persons(item.support_ids)
                ))
            if item.obsolete and not before.obsolete:
                lines.append(tr("• Nieaktualne: {item}").format(item=label))
            elif item.done and not before.done:
                lines.append(tr("• Zamknięte: {item}").format(item=label))
            elif before.done and not item.done:
                lines.append(tr("• Wznowione: {item} ({status})").format(item=label, status=STATUS_NAMES[item.status]))
            elif item.status == "blocked" and before.status != "blocked":
                lines.append(tr("• Zablokowane: {item}").format(item=label))
            elif before.obsolete != item.obsolete or (item.kind == "decision" and before.status != item.status):
                lines.append(tr("• {ref}: status {old} → {new}").format(
                    ref=ref, old=STATUS_NAMES[before.shown_status], new=STATUS_NAMES[item.shown_status]
                ))
            if "prosba-o-przesuniecie" in item.labels and "prosba-o-przesuniecie" not in before.labels:
                lines.append(tr("• Prośba o przesunięcie: {item} (komentarz w Jirze)").format(item=label))
        for key, item in old.items():
            if key in new:
                continue
            if key in (rejected or ()):
                lines.append(tr("• Odrzucone: {item}").format(item=self.fmt.label(item, 60)))
            else:
                lines.append(tr("• Zniknęło z Jiry: {ref} ({key})").format(ref=escape(item.ref), key=key))
        return lines

    # --- kopia planu do raportów (Z35) ----------------------------------

    def export_xlsx(self, path: Path, items: dict[str, Item]) -> Path:
        book = Workbook()
        tasks = book.active
        tasks.title = tr("Zadania")
        tasks.append([tr(h) for h in (
            N_("ID"), N_("Klucz"), N_("Tytuł"), N_("Epik"), N_("Odpowiedzialny"), N_("Wsparcie"), N_("Start"),
            N_("Termin"), N_("Status"),
        )])

        def epic_of(item: Item) -> str:
            node = items.get(item.parent_key or "")
            while node and node.kind != "epic":
                node = items.get(node.parent_key or "")
            return code_name(epic_code(node.summary)) if node else ""

        for item in sorted(items.values(), key=lambda i: (i.kind != "task", i.ref)):
            if item.kind not in ("task", "subtask"):
                continue
            tasks.append([
                item.plan_id or "", item.key, item.title, epic_of(item),
                ", ".join(self.people.responsible(item, items)), ", ".join(self.people.support(item)),
                item.start, item.due, STATUS_NAMES[item.shown_status],
            ])
        decisions = book.create_sheet(tr("Decyzje"))
        decisions.append([tr(h) for h in (N_("ID"), N_("Klucz"), N_("Tytuł"), N_("Status"), N_("Osoby"), N_("Termin"))])
        for item in sorted((i for i in items.values() if i.kind == "decision"), key=lambda i: i.ref):
            decisions.append([
                item.plan_id or "", item.key, item.title, STATUS_NAMES[item.shown_status],
                ", ".join(self.people.decision_people(item, items)), item.due,
            ])
        for sheet, widths in ((tasks, [10, 11, 70, 10, 18, 18, 12, 12, 14]), (decisions, [8, 11, 70, 14, 24, 12])):
            for index, width in enumerate(widths, start=1):
                sheet.column_dimensions[get_column_letter(index)].width = width
            for cell in sheet[1]:
                cell.font = Font(bold=True)
            for row in sheet.iter_rows(min_row=2):
                for cell in row:
                    if cell.data_type == "f":  # tytuł z Jiry zaczynający się od „=” to tekst, nigdy formuła
                        cell.data_type = "s"
                    cell.alignment = Alignment(vertical="top", wrap_text=True)
                    if isinstance(cell.value, date):
                        cell.number_format = "DD/MM/YYYY"
            sheet.freeze_panes = "A2"
            sheet.auto_filter.ref = sheet.dimensions
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(".tmp")
        book.save(temp)
        os.replace(temp, path)
        return path
