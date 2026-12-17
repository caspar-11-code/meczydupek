"""Logika komend (docs/04, rozdz. 4) – niezależna od Discorda."""

from __future__ import annotations

import calendar as month_calendar
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

from .adf import text_to_adf
from .config import parse_date_pl
from .content_filter import REFUSAL, is_forbidden
from .messages import KIND_NAMES, STATUS_NAMES, escape, fmt_date, fmt_month, shorten
from .model import Item, epic_code
from .reports import code_name
from .service import CHANNEL, Outgoing, Service


class ActionError(Exception):
    """Komunikat dla osoby, która wywołała komendę."""


@dataclass(frozen=True)
class Actor:
    name: str  # imię z config albo nazwa z Discorda (osoba z rolą zespołu)
    known: bool = True  # wpisana w config.people


@dataclass
class Result:
    reply: str
    notify: list[Outgoing] = field(default_factory=list)


def parse_month(value: str) -> date:
    match = re.fullmatch(r"\s*(0?[1-9]|1[0-2])/(20\d\d)\s*", value or "")
    if not match:
        raise ActionError("Podaj miesiąc w formacie MM/RRRR, np. 03/2027.")
    return date(int(match.group(2)), int(match.group(1)), 1)


def month_end(day: date) -> date:
    return day.replace(day=month_calendar.monthrange(day.year, day.month)[1])


def parse_window(value: str) -> tuple[date, date]:
    parts = [p for p in re.split(r"\s*[–—-]\s*", (value or "").strip()) if p]
    if len(parts) == 1:
        parts = parts * 2
    if len(parts) != 2:
        raise ActionError("Okno podaj jako MM/RRRR–MM/RRRR, np. 02/2027–03/2027.")
    start, end = parse_month(parts[0]), month_end(parse_month(parts[1]))
    if end < start:
        raise ActionError("Koniec okna jest przed początkiem.")
    return start, end


def parse_due(value: str) -> date:
    """Termin z /dodaj: DD/MM/RRRR albo MM/RRRR (koniec miesiąca)."""
    text = (value or "").strip()
    if re.fullmatch(r"\d{1,2}/\d{1,2}/20\d\d", text):
        try:
            return datetime.strptime(text, "%d/%m/%Y").date()
        except ValueError:
            pass
    elif re.fullmatch(r"\d{1,2}/20\d\d", text):
        return month_end(parse_month(text))
    raise ActionError("Termin podaj jako DD/MM/RRRR albo MM/RRRR, np. 31/01/2027 albo 01/2027.")


def _check_text(*values: str | None) -> None:
    if any(is_forbidden(v) for v in values):
        raise ActionError(REFUSAL)


class Actions:
    def __init__(self, service: Service, assistant: Any = None):
        self.service = service
        self.assistant = assistant  # etap AI (opcjonalny)

    @property
    def items(self) -> dict[str, Item]:
        return self.service.items

    @property
    def people(self):
        return self.service.people

    # --- pomocnicze ---------------------------------------------------------

    def find(self, ref: str) -> Item:
        wanted = (ref or "").strip().lower()
        if not wanted:
            raise ActionError("Podaj ID z planu (np. R1-02) albo klucz z Jiry (np. PROJ-12).")
        for item in self.items.values():
            if item.key.lower() == wanted or (item.plan_id and item.plan_id.lower() == wanted):
                return item
        raise ActionError(f"Nie znalazłem „{escape(ref.strip())}”. Sprawdź ID albo klucz (lista: /moje, /plan).")

    def owners(self, item: Item) -> list[str]:
        if item.kind == "decision":
            return self.people.decision_people(item, self.items)
        return self.people.responsible(item, self.items)

    def can_change(self, actor: Actor, item: Item) -> bool:
        if not actor.known:
            return False
        name = actor.name
        return (
            self.people.is_coordinator(name)
            or name in self.owners(item)
            or name in self.people.support(item)
            or name == self.people.leader(item, self.items)
        )

    def _require(self, actor: Actor, item: Item) -> None:
        if not self.can_change(actor, item):
            raise ActionError(
                "To mogą zmienić: osoba odpowiedzialna, wsparcie, lider rezultatu albo koordynacja."
            )

    def _jira(self):
        client, schema = self.service._require_jira()
        return client, schema

    def _comment(self, key: str, text: str, actor: Actor) -> None:
        client, _ = self._jira()
        client.add_comment(key, text_to_adf(f"{text}\nprzez Discord: {actor.name}"))

    def _notify(self, actor: Actor, targets: list[str], text: str) -> list[Outgoing]:
        """Bez koordynacji, gdy nie chce przypomnień – zobaczy to w raportach."""
        unique = [t for t in dict.fromkeys(targets) if t != actor.name and self.service.rules.gets_reminders(t)]
        return [Outgoing(t, text) for t in unique]

    def _transition(self, actor: Actor, item: Item, role: str, note: str) -> Item:
        client, schema = self._jira()
        client.transition_to(item.key, schema.statuses[role])
        self._comment(item.key, note, actor)
        return self.service.refresh(item.key)

    def _status_target(self, actor: Actor, ref: str) -> Item:
        item = self.find(ref)
        if item.kind not in ("task", "subtask", "decision"):
            raise ActionError("Status przez bota zmieniamy dla zadań, podzadań i decyzji.")
        self._require(actor, item)
        return item

    # --- zmiany statusu -------------------------------------------------------

    def wtoku(self, actor: Actor, ref: str) -> Result:
        item = self._status_target(actor, ref)
        if item.status == "in_progress":
            return Result(f"{self.service.fmt.ref(item)} już jest W toku.")
        item = self._transition(actor, item, "in_progress", "Status: W toku")
        return Result(f"{self.service.fmt.label(item)} – status: W toku.")

    def zrobione(self, actor: Actor, ref: str, comment: str | None = None) -> Result:
        _check_text(comment)
        item = self._status_target(actor, ref)
        if item.done:
            return Result(f"{self.service.fmt.ref(item)} już jest Gotowe.")
        note = "Status: Gotowe" + (f"\n{comment.strip()}" if comment and comment.strip() else "")
        item = self._transition(actor, item, "done", note)
        leader = self.people.leader(item, self.items)
        info = f"Info: {self.service.fmt.label(item)} – Gotowe (zgłasza {actor.name})."
        if comment:
            info += f" Komentarz: „{escape(shorten(comment, 200))}”"
        return Result(f"Brawo – {self.service.fmt.label(item)} jest Gotowe.", self._notify(actor, [leader], info))

    def blokada(self, actor: Actor, ref: str, reason: str) -> Result:
        if not (reason or "").strip():
            raise ActionError("Opisz, co blokuje: /blokada <ID> <opis>.")
        _check_text(reason)
        item = self._status_target(actor, ref)
        item = self._transition(actor, item, "blocked", f"Blokada: {reason.strip()}")
        info = f"Blokada: {self.service.fmt.label(item)} (zgłasza {actor.name}) – „{escape(shorten(reason, 300))}”"
        targets = [self.people.leader(item, self.items), self.people.coordinator]
        notify = self._notify(actor, targets, info)
        follow = "Info idzie dalej." if notify else "Blokada będzie w raporcie."
        return Result(f"Zapisane: {self.service.fmt.ref(item)} – Zablokowane. {follow}", notify)

    def odblokuj(self, actor: Actor, ref: str) -> Result:
        item = self._status_target(actor, ref)
        if item.status != "blocked":
            raise ActionError(f"{item.ref} nie jest zablokowane (status: {STATUS_NAMES[item.status]}).")
        item = self._transition(actor, item, "in_progress", "Odblokowane – status: W toku")
        return Result(f"{self.service.fmt.label(item)} – znowu W toku.")

    def przesun(self, actor: Actor, ref: str, month: str, reason: str) -> Result:
        wanted = parse_month(month)
        if not (reason or "").strip():
            raise ActionError("Podaj powód: /przesun <ID> <MM/RRRR> <powód>.")
        _check_text(reason)
        item = self._status_target(actor, ref)
        client, _ = self._jira()
        self._comment(item.key, f"Prośba o przesunięcie na {fmt_month(wanted)}: {reason.strip()}", actor)
        client.edit_issue(item.key, update={"labels": [{"add": "prosba-o-przesuniecie"}]})
        item = self.service.refresh(item.key)
        info = (
            f"Prośba o przesunięcie: {self.service.fmt.label(item)} – na {fmt_month(wanted)} "
            f"(prosi {actor.name}): „{escape(shorten(reason, 300))}”. Termin w Jirze bez zmian: {fmt_date(item.due)}."
        )
        targets = [self.people.leader(item, self.items), self.people.coordinator]
        return Result(
            "Prośba zapisana w Jirze. Termin zmienia lider albo koordynacja.",
            self._notify(actor, targets, info),
        )

    # --- nowe elementy ----------------------------------------------------------

    def pomysl(self, actor: Actor, text: str) -> Result:
        text = " ".join((text or "").split())
        if len(text) < 5:
            raise ActionError("Opisz pomysł jednym zdaniem.")
        _check_text(text)
        client, schema = self._jira()
        today = self.service.today()
        description = f"Autor: {actor.name}, {fmt_date(today)}\n\n{text}\n\nprzez Discord: {actor.name}"
        created = client.create_issue({
            "project": {"id": schema.project_id},
            "issuetype": {"id": schema.types["idea"]},
            "summary": shorten(text, 200),
            "description": text_to_adf(description),
        })
        client.transition_to(created["key"], schema.statuses["ideas"])
        item = self.service.refresh(created["key"])
        hint = self.assistant.idea_hint(item) if self.assistant else None
        if hint and not is_forbidden(hint):
            client.add_comment(item.key, text_to_adf(f"Podpowiedź AI (do sprawdzenia):\n{hint}"))
        return Result(f"Pomysł zapisany: {self.service.fmt.label(item)}. Dzięki!")

    def _epics(self) -> dict[str, Item]:
        result = {}
        for item in self.items.values():
            if item.kind == "epic":
                code = epic_code(item.summary)
                if code:
                    result[code] = item
        return result

    def find_epic(self, value: str) -> Item:
        epics = self._epics()
        wanted = value.strip().upper().replace("PKT ", "P").replace("PKT", "P")
        if wanted in epics:
            return epics[wanted]
        for item in epics.values():
            if item.key.upper() == wanted:
                return item
        raise ActionError("Nie znam takiego epiku. Dostępne: " + ", ".join(code_name(c) for c in sorted(epics)))

    def dodaj(
        self, actor: Actor, title: str, epic: str | None = None, description: str | None = None, due: str | None = None
    ) -> Result:
        title = " ".join((title or "").split())
        if len(title) < 5:
            raise ActionError("Podaj tytuł zadania.")
        _check_text(title, description)
        client, schema = self._jira()
        epic_item = self.find_epic(epic) if epic and epic.strip() else None
        due_date = parse_due(due) if due and due.strip() else None
        if due_date and due_date < self.service.today():
            raise ActionError("Termin jest w przeszłości.")
        body = (description or "").strip()
        body = f"{body}\n\n" if body else ""
        body += f"Dodane {fmt_date(self.service.today())} przez Discord: {actor.name}. Czeka na akceptację (/akceptuj – może każdy z zespołu)."
        fields = {
            "project": {"id": schema.project_id},
            "issuetype": {"id": schema.types["task"]},
            "summary": shorten(title, 200),
            "description": text_to_adf(body),
            "labels": ["do-akceptacji"],
        }
        if epic_item:
            fields["parent"] = {"key": epic_item.key}
        if due_date:
            fields["duedate"] = due_date.isoformat()
        created = client.create_issue(fields)
        item = self.service.refresh(created["key"])
        leader = self.people.leader(item, self.items)
        info = (
            f"Nowe zadanie do akceptacji: {self.service.fmt.label(item)} ({item.key}), dodaje {actor.name}, "
            + (f"termin {fmt_date(due_date)}. /akceptuj {item.key} <osoba>" if due_date
               else f"/akceptuj {item.key} <osoba> <MM/RRRR>–<MM/RRRR>")
        )
        when = f", termin {fmt_date(due_date)}" if due_date else ""
        return Result(
            f"Dodane: {self.service.fmt.label(item)}{when} – czeka na akceptację: /akceptuj {item.key} <osoba>"
            + ("" if due_date else " <okno>") + " (może każdy z zespołu).",
            self._notify(actor, [leader, self.people.coordinator], info),
        )

    def akceptuj(self, actor: Actor, ref: str, person: str, window: str | None = None) -> Result:
        item = self.find(ref)
        if "do-akceptacji" not in item.labels:
            raise ActionError("To zadanie nie czeka na akceptację. Zmiany planu robi się w Jirze.")
        if not actor.known:
            raise ActionError("Akceptować mogą osoby z zespołu wpisane w konfiguracji bota.")
        name = self.people.find(person)
        if not name:
            raise ActionError("Nie znam tej osoby. Wybierz: " + ", ".join(n for n in self.service.cfg.people if not self.people.is_coordinator(n)))
        if self.people.is_coordinator(name) or not self.service.cfg.people[name].assign_tasks:
            raise ActionError("Koordynacji nie przypisujemy zadań.")
        account = self.people.jira_id(name)
        if not account:
            raise ActionError(f"{name} nie ma jeszcze konta w Jirze w konfiguracji bota.")
        if window and window.strip():
            start, end = parse_window(window)
        elif item.due:
            start, end = min(self.service.today(), item.due), item.due
        else:
            raise ActionError("To zadanie nie ma terminu – podaj okno MM/RRRR–MM/RRRR, np. 01/2027–02/2027.")
        client, schema = self._jira()
        client.edit_issue(
            item.key,
            fields={"assignee": {"accountId": account}, "duedate": end.isoformat(), schema.field_start: start.isoformat()},
            update={"labels": [{"remove": "do-akceptacji"}]},
        )
        self._comment(item.key, f"Zaakceptowane: {name}, okno {fmt_month(start)}–{fmt_month(end)}", actor)
        item = self.service.refresh(item.key)
        info = f"Nowe zadanie dla Ciebie: {self.service.fmt.label(item)}, okno {fmt_month(start)}–{fmt_month(end)}."
        return Result(
            f"Zaakceptowane: {self.service.fmt.label(item)} – {name}, {fmt_month(start)}–{fmt_month(end)}.",
            self._notify(actor, [name], info),
        )

    def urlop(self, actor: Actor, start: str, end: str, who: str | None = None) -> Result:
        if not actor.known:
            raise ActionError("Urlop mogą zgłaszać osoby z zespołu wpisane w konfiguracji bota.")
        name = actor.name
        if who and who.strip():
            target = self.people.find(who)
            if not target:
                raise ActionError("Nie znam tej osoby.")
            if target != actor.name and not self.people.is_coordinator(actor.name):
                raise ActionError("Urlop dla innej osoby może ustawić tylko koordynacja.")
            name = target
        try:
            first, last = parse_date_pl(start), parse_date_pl(end)
        except ValueError:
            raise ActionError("Daty w formacie DD/MM/RRRR, np. /urlop 21/12/2026 31/12/2026.") from None
        if last < first:
            raise ActionError("Koniec urlopu jest przed początkiem.")
        self.service.store.add_vacation(name, first, last)
        return Result(f"Przypomnienia dla: {name} wstrzymane od {fmt_date(first)} do {fmt_date(last)}.")

    # --- odczyt -------------------------------------------------------------------

    def moje(self, actor: Actor, scope: str = "miesiac") -> Result:
        if not actor.known:
            raise ActionError("Nie ma Cię jeszcze w konfiguracji bota – napisz do koordynacji.")
        rules = self.service.rules
        today = self.service.today()
        calendar = self.service.calendar
        if scope == "tydzien":
            start, end = calendar.week_bounds(today)
        elif scope == "miesiac":
            start, end = calendar.month_bounds(today)
        else:
            start, end = date.min, date.max

        def in_scope(item: Item) -> bool:
            if scope == "wszystko":
                return True
            if item.due and item.due < today:
                return True
            return bool(item.due and item.start and item.start <= end and item.due >= start)

        name = actor.name
        tasks = [i for i in self.items.values() if rules.open_task(i) and in_scope(i)]
        own = [i for i in tasks if name in self.people.responsible(i, self.items)]
        helping = [i for i in tasks if name in self.people.support(i) and i not in own]
        decisions = [
            i for i in self.items.values()
            if rules.open_decision(i) and name in self.people.decision_people(i, self.items)
            and (scope == "wszystko" or (i.due and (i.due < today or i.due <= max(end, today + timedelta(days=14)))))
        ]
        order = lambda i: (i.due or date.max, i.ref)  # noqa: E731
        label = {"tydzien": "w tym tygodniu", "miesiac": "w tym miesiącu", "wszystko": "wszystko"}.get(scope, scope)
        lines = [f"Twoje pozycje ({label}):"]

        def line(item: Item) -> str:
            overdue = " **po terminie**" if item.due and item.due < today else ""
            return f"• {self.service.fmt.label(item, 70)} – do {fmt_date(item.due)}, {STATUS_NAMES[item.status]}{overdue}"

        if own:
            lines.append("**Odpowiadasz:**")
            for item in sorted(own, key=order):
                lines.append(line(item))
                subtasks = [s for s in self.items.values() if s.parent_key == item.key and s.kind == "subtask"]
                if subtasks:
                    left = [s.plan_id.split("/")[-1] if s.plan_id else s.key for s in subtasks if not s.done]
                    lines.append(f"  podzadania: {len(subtasks) - len(left)}/{len(subtasks)} gotowe; otwarte: {', '.join(left) or '–'}")
        own_subtasks = [
            s for s in self.items.values()
            if s.kind == "subtask" and not s.done and name in self.people.responsible(s, self.items)
            and self.items.get(s.parent_key or "") not in own
        ]
        if own_subtasks:
            lines.append("**Podzadania:** " + ", ".join(self.service.fmt.ref(s) for s in sorted(own_subtasks, key=lambda s: s.ref)))
        if helping:
            lines.append("**Wspierasz:**")
            lines += [line(i) for i in sorted(helping, key=order)]
        if decisions:
            lines.append("**Decyzje:**")
            lines += [line(i) for i in sorted(decisions, key=order)]
        if len(lines) == 1:
            lines.append("Nic otwartego w tym zakresie.")
        return Result("\n".join(lines))

    def zadanie(self, ref: str) -> Result:
        item = self.find(ref)
        fmt = self.service.fmt
        people = self.people
        lines = [f"{fmt.label(item, 150)} ({item.key}, {KIND_NAMES.get(item.kind, 'element')})"]
        lines.append(f"Status: {STATUS_NAMES[item.status]}")
        epic = self.items.get(item.parent_key or "")
        if epic:
            lines.append(f"Nadrzędne: {fmt.label(epic, 80)}")
        lines.append(f"Odpowiada: {people.public_names(self.owners(item))}")
        support = people.support(item)
        if support:
            lines.append(f"Wsparcie: {people.public_names(support)}")
        if item.start or item.due:
            lines.append(f"Okno: {fmt_date(item.start)} – {fmt_date(item.due)}")
        if item.labels:
            lines.append(f"Etykiety: {', '.join(escape(x) for x in item.labels)}")

        def refs(keys: list[str]) -> str:
            return ", ".join(f"{fmt.ref(self.items[k])} ({STATUS_NAMES[self.items[k].status]})" for k in keys if k in self.items)

        if item.blocked_by:
            lines.append(f"Zależy od: {refs(item.blocked_by)}")
        if item.blocks:
            lines.append(f"Blokuje: {refs(item.blocks)}")
        if item.relates:
            lines.append(f"Powiązane: {refs(item.relates)}")
        subtasks = sorted((s for s in self.items.values() if s.parent_key == item.key and s.kind == "subtask"), key=lambda s: s.ref)
        if subtasks:
            lines.append("Podzadania:")
            lines += [f"• {fmt.label(s, 60)} – {STATUS_NAMES[s.status]}" for s in subtasks]
        if item.description:
            if is_forbidden(item.description):
                lines.append("Opis: (zobacz w Jirze)")
            else:
                text = item.description.strip()
                if len(text) > 900:
                    text = text[:899].rstrip() + "…"
                lines.append(f"Opis:\n{text.replace('@', '@' + chr(0x200b))}")
        return Result("\n".join(lines))

    def ustalenia(self) -> Result:
        today = self.service.today()
        open_ones = [i for i in self.items.values() if self.service.rules.open_decision(i)]
        if not open_ones:
            return Result("Brak otwartych decyzji.")
        lines = ["Otwarte decyzje (U – zespół, A – partner, S – do sprawdzenia, Z – do potwierdzenia):"]
        for item in sorted(open_ones, key=lambda i: (i.due or date.max, i.ref)):
            who = self.people.public_names(self.people.decision_people(item, self.items))
            due = f"termin {fmt_date(item.due)}" if item.due else "bez terminu"
            late = " **po terminie**" if item.due and item.due < today else ""
            lines.append(f"• {self.service.fmt.label(item, 70)} – {due}, {who}{late}")
        return Result("\n".join(lines))

    def ustalone(self, query: str | None = None) -> Result:
        def fold(value: str) -> str:
            return value.lower().translate(str.maketrans("ąćęłńóśźż", "acelnoszz"))

        done = [i for i in self.items.values() if i.kind == "decision" and i.done]
        if query and query.strip():
            wanted = fold(query.strip())
            done = [i for i in done if wanted in fold(f"{i.summary}\n{i.description}")]
        if not done:
            return Result("Nie znalazłem takich ustaleń.")

        def number(item: Item) -> tuple:
            match = re.match(r"([ZUAS])(\d+)", item.plan_id or "")
            return (match.group(1), int(match.group(2))) if match else ("~", 0)

        done.sort(key=number)
        lines = [f"Ustalenia ({len(done)}):"]
        lines += [f"• {self.service.fmt.label(i, 80)}" for i in done[:25]]
        if len(done) > 25:
            lines.append(f"…i jeszcze {len(done) - 25} – zawęź: /ustalone <słowo>.")
        return Result("\n".join(lines))

    def plan(self) -> Result:
        jira = self.service.cfg.jira
        if jira.board_id:
            base = f"{jira.site}/jira/software/projects/{jira.project_key}/boards/{jira.board_id}"
            return Result(f"Tablica: <{base}>\nOś czasu: <{base}/timeline>")
        return Result(f"Projekt w Jirze: <{jira.site}/browse/{jira.project_key}>")

    def podsumowanie(self, scope: str = "tydzien") -> Result:
        today = self.service.today()
        reports = self.service.reports
        if scope == "miesiac":
            return Result(reports.monthly_overview(today, self.items))
        public, _ = reports.weekly_summary(today, self.items, self.service.baseline_done())
        return Result(f"{reports.weekly_overview(today, self.items)}\n\n{public}")

    def pomoc(self, *, admin: bool = False, ai: bool = False) -> Result:
        lines = [
            "Komendy Męczydupka:",
            "/moje [tydzien|miesiac|wszystko] – moje zadania i decyzje",
            "/zadanie <ID> – szczegóły",
            "/wtoku, /zrobione <ID> [komentarz], /blokada <ID> <opis>, /odblokuj <ID>",
            "/przesun <ID> <MM/RRRR> <powód> – prośba o inny termin",
            "/pomysl <tekst> – pomysł do Jiry · /dodaj <tytuł> [epik] [opis] – nowe zadanie",
            "/akceptuj <klucz> <osoba> <MM/RRRR–MM/RRRR> – lider albo koordynacja",
            "/ustalenia – otwarte decyzje · /ustalone [szukaj] – ustalenia",
            "/podsumowanie [tydzien|miesiac] · /urlop <od> <do> · /plan · /pomoc",
        ]
        if ai:
            lines.append("/zapytaj <pytanie> · /podpowiedz <ID> – odpowiedzi AI (lokalnie na serwerze)")
        if admin:
            lines.append(
                "Admin: /mdk-status, /mdk-sync, /mdk-podglad <dni>, /mdk-oglos, /mdk-tryb, "
                "/mdk-reindeks [nowe:zatwierdz]"
            )
        return Result("\n".join(lines))

    def oglos(self) -> Result:
        text = self.service.announcement()
        if not text:
            return Result("Brak zmian do ogłoszenia (raport zmian powstaje codziennie o 08:00).")
        return Result("Ogłoszenie wysłane na kanał.", [Outgoing(CHANNEL, text)])
