"""Logika komend (docs/pl/04, rozdz. 4) – niezależna od Discorda."""

from __future__ import annotations

import calendar as month_calendar
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

from .adf import text_to_adf
from .config import parse_date_pl
from .content_filter import REFUSAL, is_forbidden
from .i18n import N_, tr
from .messages import KIND_NAMES, STATUS_NAMES, escape, fmt_date, fmt_month, shorten
from .model import ACCEPT_LABEL, OBSOLETE_LABEL, REJECTED_LABEL, Item, epic_code, proposal_author
from .reports import code_name
from .service import CHANNEL, Outgoing, Service


class ActionError(Exception):
    """Komunikat dla osoby, która wywołała komendę."""


@dataclass(frozen=True)
class Actor:
    name: str  # imię z config albo nazwa z Discorda (osoba z rolą zespołu)
    known: bool = True  # wpisana w config.people
    via: str | None = None  # login w panelu administratora (zmiana z panelu, nie z Discorda)
    label: str | None = None  # jak pisać o tej osobie w powiadomieniach (np. „koordynacja”)

    @property
    def shown(self) -> str:
        return self.label or self.name


@dataclass
class Result:
    reply: str
    notify: list[Outgoing] = field(default_factory=list)


def parse_month(value: str) -> date:
    match = re.fullmatch(r"(0?[1-9]|1[0-2])/(20\d\d)", (value or "").strip())
    if not match:
        raise ActionError(tr("Podaj miesiąc w formacie MM/RRRR, np. 03/2027."))
    return date(int(match.group(2)), int(match.group(1)), 1)


def month_end(day: date) -> date:
    return day.replace(day=month_calendar.monthrange(day.year, day.month)[1])


def parse_window(value: str) -> tuple[date, date]:
    parts = [p.strip() for p in re.split(r"[–—-]", value or "") if p.strip()]
    if len(parts) == 1:
        parts = parts * 2
    if len(parts) != 2:
        raise ActionError(tr("Okno podaj jako MM/RRRR–MM/RRRR, np. 02/2027–03/2027."))
    start, end = parse_month(parts[0]), month_end(parse_month(parts[1]))
    if end < start:
        raise ActionError(tr("Koniec okna jest przed początkiem."))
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
    raise ActionError(tr("Termin podaj jako DD/MM/RRRR albo MM/RRRR, np. 31/01/2027 albo 01/2027."))


def _check_text(*values: str | None) -> None:
    if any(is_forbidden(v) for v in values):
        raise ActionError(tr(REFUSAL))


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
            raise ActionError(tr("Podaj ID z planu (np. R1-02) albo klucz z Jiry (np. {key}-12).").format(
                key=self.service.cfg.jira.project_key
            ))
        for item in self.items.values():
            if item.key.lower() == wanted or (item.plan_id and item.plan_id.lower() == wanted):
                return item
        raise ActionError(tr("Nie znalazłem „{ref}”. Sprawdź ID albo klucz (lista: /moje, /plan).").format(ref=escape(ref.strip())))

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
            raise ActionError(tr("To mogą zmienić: osoba odpowiedzialna, wsparcie, lider rezultatu albo koordynacja."))

    def _jira(self):
        client, schema = self.service._require_jira()
        return client, schema

    def _comment(self, key: str, text: str, actor: Actor) -> None:
        client, _ = self._jira()
        if actor.via:
            note = tr("{text}\nprzez panel administratora: {login}").format(text=text, login=actor.via)
        else:
            note = tr("{text}\nprzez Discord: {name}").format(text=text, name=actor.name)
        client.add_comment(key, text_to_adf(note))

    def _notify(self, actor: Actor, targets: list[str], text: str) -> list[Outgoing]:
        """Bez koordynacji, gdy nie chce przypomnień – zobaczy to w raportach."""
        unique = [t for t in dict.fromkeys(targets) if t != actor.name and self.service.rules.gets_reminders(t)]
        return [Outgoing(t, text) for t in unique]

    def _proposer(self, item: Item) -> list[str]:
        """Kto zgłosił propozycję z /dodaj, która jeszcze czeka: osoba z config z ID konta Discorda (gość – nikt)."""
        author = proposal_author(item.description) if ACCEPT_LABEL in item.labels else None
        return [author] if author in self.service.cfg.people and self.service.cfg.people[author].discord_id else []

    @staticmethod
    def _told(proposer: list[str], notify: list[Outgoing]) -> str:
        """Dopisek do odpowiedzi, gdy wiadomość idzie do zgłaszającego propozycję."""
        return tr("{name} dostanie o tym wiadomość.").format(name=proposer[0]) if any(o.to in proposer for o in notify) else ""

    def _transition(self, actor: Actor, item: Item, role: str, note: str) -> Item:
        client, schema = self._jira()
        # Zadanie wraca albo jednak jest zrobione: „nieaktualne” przestaje obowiązywać. Zrobiona propozycja nie czeka na akceptację.
        stale = [x for x in item.labels if x == OBSOLETE_LABEL or (x == ACCEPT_LABEL and role == "done")]
        if stale:
            client.edit_issue(item.key, update={"labels": [{"remove": x} for x in stale]})
        if not (item.done and role == "done"):
            client.transition_to(item.key, schema.statuses[role])
        self._comment(item.key, note, actor)
        return self.service.refresh(item.key)

    def _status_target(self, actor: Actor, ref: str) -> Item:
        item = self.find(ref)
        if item.kind not in ("task", "subtask", "decision"):
            raise ActionError(tr("Status przez bota zmieniamy dla zadań, podzadań i decyzji."))
        self._require(actor, item)
        return item

    # --- zmiany statusu -------------------------------------------------------

    def wtoku(self, actor: Actor, ref: str) -> Result:
        item = self._status_target(actor, ref)
        if item.status == "in_progress":
            return Result(tr("{ref} już jest W toku.").format(ref=self.service.fmt.ref(item)))
        item = self._transition(actor, item, "in_progress", tr("Status: {status}").format(status=STATUS_NAMES["in_progress"]))
        return Result(tr("{item} – status: W toku.").format(item=self.service.fmt.label(item)))

    def zrobione(self, actor: Actor, ref: str, comment: str | None = None) -> Result:
        _check_text(comment)
        item = self._status_target(actor, ref)
        if item.obsolete:  # oznaczone jako nieaktualne, a jednak zrobione – na świeżym stanie z Jiry
            item = self.service.refresh(item.key)
        if item.done and not item.obsolete:
            return Result(tr("{ref} już jest Gotowe.").format(ref=self.service.fmt.ref(item)))
        note = tr("Status: {status}").format(status=STATUS_NAMES["done"])
        note += f"\n{comment.strip()}" if comment and comment.strip() else ""
        proposer = self._proposer(item)  # zanim zniknie etykieta „do-akceptacji”
        item = self._transition(actor, item, "done", note)
        leader = self.people.leader(item, self.items)
        info = tr("Info: {item} – Gotowe (zgłasza {name}).").format(item=self.service.fmt.label(item), name=actor.shown)
        if comment:
            info += tr(" Komentarz: „{comment}”").format(comment=escape(shorten(comment, 200)))
        notify = self._notify(actor, [leader, *proposer], info)
        reply = tr("Brawo – {item} jest Gotowe.").format(item=self.service.fmt.label(item))
        return Result(f"{reply} {self._told(proposer, notify)}".strip(), notify)

    def blokada(self, actor: Actor, ref: str, reason: str) -> Result:
        if not (reason or "").strip():
            raise ActionError(tr("Opisz, co blokuje: /blokada <ID> <opis>."))
        _check_text(reason)
        item = self._status_target(actor, ref)
        item = self._transition(actor, item, "blocked", tr("Blokada: {reason}").format(reason=reason.strip()))
        info = tr("Blokada: {item} (zgłasza {name}) – „{reason}”").format(
            item=self.service.fmt.label(item), name=actor.shown, reason=escape(shorten(reason, 300))
        )
        targets = [self.people.leader(item, self.items), self.people.coordinator]
        notify = self._notify(actor, targets, info)
        follow = tr("Info idzie dalej.") if notify else tr("Blokada będzie w raporcie.")
        return Result(tr("Zapisane: {ref} – Zablokowane. {follow}").format(ref=self.service.fmt.ref(item), follow=follow), notify)

    def odblokuj(self, actor: Actor, ref: str) -> Result:
        item = self._status_target(actor, ref)
        if item.status != "blocked":
            raise ActionError(tr("{ref} nie jest zablokowane (status: {status}).").format(
                ref=item.ref, status=STATUS_NAMES[item.status]
            ))
        item = self._transition(actor, item, "in_progress", tr("Odblokowane – status: W toku"))
        return Result(tr("{item} – znowu W toku.").format(item=self.service.fmt.label(item)))

    def nieaktualne(self, actor: Actor, ref: str, reason: str) -> Result:
        """Zadanie albo decyzja, która straciła sens: status Gotowe z etykietą „nieaktualne” i powodem w komentarzu.

        Bot nie liczy jej jako zrobionej (podsumowania, brief, ustalenia, postęp podzadań). Działa też na już zamkniętej:
        dochodzi sama etykieta. Najpierw etykieta, potem status: gdy drugi krok się nie uda, zadanie zostaje otwarte,
        a nie „zrobione”. Powrót: /wtoku (bot zdejmuje etykietę)."""
        reason = " ".join((reason or "").split())[:500]
        if not reason:
            raise ActionError(tr("Napisz krótko, dlaczego: /nieaktualne <ID> <powód>."))
        _check_text(reason)
        item = self._status_target(actor, ref)
        item = self.service.refresh(item.key)  # świeży stan: czy jest już zamknięte i jakie ma etykiety
        if item.obsolete:
            return Result(tr("{ref} już jest oznaczone jako nieaktualne.").format(ref=self.service.fmt.ref(item)))
        client, schema = self._jira()
        was_open, proposer = not item.done, self._proposer(item)
        labels = [{"remove": ACCEPT_LABEL}] if ACCEPT_LABEL in item.labels else []
        client.edit_issue(item.key, update={"labels": [*labels, {"add": OBSOLETE_LABEL}]})
        if was_open:
            client.transition_to(item.key, schema.statuses["done"])
        self._comment(item.key, tr("Nieaktualne: {reason}").format(reason=reason), actor)
        item = self.service.refresh(item.key)
        label = self.service.fmt.label(item)
        notify: list[Outgoing] = []
        if was_open:  # zamyka komuś otwartą pracę; przy już zamkniętym zadaniu wystarczy wpis w raporcie zmian
            info = tr("Info: {item} – nieaktualne (zgłasza {name}). Powód: „{reason}”").format(
                item=label, name=actor.shown, reason=escape(shorten(reason, 300))
            )
            assigned = self.people.by_jira(item.assignee_id)
            notify = self._notify(actor, [*([assigned] if assigned else []), self.people.leader(item, self.items), *proposer], info)
        reply = tr(
            "Zapisane: {item} – nieaktualne. Zamknięte, ale nie liczy się jako zrobione. Powrót do zadania: /wtoku {ref}"
        ).format(item=label, ref=item.ref)
        return Result(f"{reply}\n{self._told(proposer, notify)}".strip(), notify)

    def przesun(self, actor: Actor, ref: str, month: str, reason: str) -> Result:
        wanted = parse_month(month)
        if not (reason or "").strip():
            raise ActionError(tr("Podaj powód: /przesun <ID> <MM/RRRR> <powód>."))
        _check_text(reason)
        item = self._status_target(actor, ref)
        client, _ = self._jira()
        self._comment(
            item.key, tr("Prośba o przesunięcie na {month}: {reason}").format(month=fmt_month(wanted), reason=reason.strip()), actor
        )
        client.edit_issue(item.key, update={"labels": [{"add": "prosba-o-przesuniecie"}]})
        item = self.service.refresh(item.key)
        info = tr(
            "Prośba o przesunięcie: {item} – na {month} (prosi {name}): „{reason}”. Termin w Jirze bez zmian: {date}."
        ).format(
            item=self.service.fmt.label(item), month=fmt_month(wanted), name=actor.shown,
            reason=escape(shorten(reason, 300)), date=fmt_date(item.due),
        )
        targets = [self.people.leader(item, self.items), self.people.coordinator]
        return Result(tr("Prośba zapisana w Jirze. Termin zmienia lider albo koordynacja."), self._notify(actor, targets, info))

    # --- nowe elementy ----------------------------------------------------------

    def pomysl(self, actor: Actor, text: str) -> Result:
        text = " ".join((text or "").split())
        if len(text) < 5:
            raise ActionError(tr("Opisz pomysł jednym zdaniem."))
        _check_text(text)
        client, schema = self._jira()
        today = self.service.today()
        description = tr("Autor: {name}, {date}\n\n{text}\n\nprzez Discord: {name}").format(
            name=actor.name, date=fmt_date(today), text=text
        )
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
            client.add_comment(item.key, text_to_adf(tr("Podpowiedź AI (do sprawdzenia):\n{hint}").format(hint=hint)))
        return Result(tr("Pomysł zapisany: {item}. Dzięki!").format(item=self.service.fmt.label(item)))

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
        raise ActionError(tr("Nie znam takiego epiku. Dostępne: {codes}").format(codes=", ".join(code_name(c) for c in sorted(epics))))

    def dodaj(
        self, actor: Actor, title: str, epic: str | None = None, description: str | None = None, due: str | None = None
    ) -> Result:
        title = " ".join((title or "").split())
        if len(title) < 5:
            raise ActionError(tr("Podaj tytuł zadania."))
        _check_text(title, description)
        client, schema = self._jira()
        epic_item = self.find_epic(epic) if epic and epic.strip() else None
        due_date = parse_due(due) if due and due.strip() else None
        if due_date and due_date < self.service.today():
            raise ActionError(tr("Termin jest w przeszłości."))
        body = (description or "").strip()
        body = f"{body}\n\n" if body else ""
        body += tr("Dodane {date} przez Discord: {name}. Czeka na akceptację (/akceptuj – może każdy z zespołu).").format(
            date=fmt_date(self.service.today()), name=actor.name
        )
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
        values = {"item": self.service.fmt.label(item), "key": item.key, "name": escape(actor.name), "date": fmt_date(due_date)}
        if due_date:
            info = tr("Nowe zadanie do akceptacji: {item} ({key}), dodaje {name}, termin {date}. /akceptuj {key} <osoba>")
            reply = tr("Dodane: {item}, termin {date} – czeka na akceptację: /akceptuj {key} <osoba> (może każdy z zespołu).")
        else:
            info = tr("Nowe zadanie do akceptacji: {item} ({key}), dodaje {name}, /akceptuj {key} <osoba> <MM/RRRR>–<MM/RRRR>")
            reply = tr("Dodane: {item} – czeka na akceptację: /akceptuj {key} <osoba> <okno> (może każdy z zespołu).")
        return Result(
            reply.format(**values), self._notify(actor, [leader, self.people.coordinator], info.format(**values))
        )

    def akceptuj(self, actor: Actor, ref: str, person: str, window: str | None = None) -> Result:
        item = self.find(ref)
        if "do-akceptacji" not in item.labels:
            raise ActionError(tr("To zadanie nie czeka na akceptację. Zmiany planu robi się w Jirze."))
        if not actor.known:
            raise ActionError(tr("Akceptować mogą osoby z zespołu wpisane w konfiguracji bota."))
        name = self.people.find(person)
        if not name:
            names = ", ".join(n for n in self.service.cfg.people if not self.people.is_coordinator(n))
            raise ActionError(tr("Nie znam tej osoby. Wybierz: {names}").format(names=names))
        if self.people.is_coordinator(name) or not self.service.cfg.people[name].assign_tasks:
            raise ActionError(tr("Koordynacji nie przypisujemy zadań."))
        account = self.people.jira_id(name)
        if not account:
            raise ActionError(tr("{name} nie ma jeszcze konta w Jirze w konfiguracji bota.").format(name=name))
        if window and window.strip():
            start, end = parse_window(window)
        elif item.due:
            start, end = min(self.service.today(), item.due), item.due
        else:
            raise ActionError(tr("To zadanie nie ma terminu – podaj okno MM/RRRR–MM/RRRR, np. 01/2027–02/2027."))
        client, schema = self._jira()
        client.edit_issue(
            item.key,
            fields={"assignee": {"accountId": account}, "duedate": end.isoformat(), schema.field_start: start.isoformat()},
            update={"labels": [{"remove": "do-akceptacji"}]},
        )
        window_text = {"start": fmt_month(start), "end": fmt_month(end)}
        self._comment(item.key, tr("Zaakceptowane: {name}, okno {start}–{end}").format(name=name, **window_text), actor)
        item = self.service.refresh(item.key)
        label = self.service.fmt.label(item)
        info = tr("Nowe zadanie dla Ciebie: {item}, okno {start}–{end}.").format(item=label, **window_text)
        return Result(
            tr("Zaakceptowane: {item} – {name}, {start}–{end}.").format(item=label, name=name, **window_text),
            self._notify(actor, [name], info),
        )

    def odrzuc(self, actor: Actor, ref: str, reason: str | None = None) -> Result:
        """Odrzucenie propozycji z /dodaj (z panelu administratora): etykieta „odrzucone”, status Gotowe i komentarz.

        Niczego nie usuwa: zadanie zostaje w Jirze, a bot przestaje je pokazywać. Zgłaszający z config.people (z ID konta
        Discorda) dostaje wiadomość, z powodem, jeśli go podano. Kolejność zapisów: najpierw status, potem etykiety – gdy
        drugi krok się nie uda, zadanie jest Gotowe i widoczne, a nie ukryte i dalej otwarte."""
        if not actor.known:
            raise ActionError(tr("Odrzucać mogą osoby z zespołu wpisane w konfiguracji bota."))
        reason = " ".join((reason or "").split())[:500]
        _check_text(reason)
        item = self.find(ref)
        if ACCEPT_LABEL in item.labels and not item.done:
            item = self.service.refresh(item.key)  # świeży stan z Jiry: ktoś mógł ją już przyjąć w Jirze
        if ACCEPT_LABEL not in item.labels or item.done:
            raise ActionError(tr("To zadanie nie czeka na akceptację. Zmiany planu robi się w Jirze."))
        author = proposal_author(item.description)
        label = self.service.fmt.label(item)
        client, schema = self._jira()
        client.transition_to(item.key, schema.statuses["done"])
        client.edit_issue(item.key, update={"labels": [{"remove": ACCEPT_LABEL}, {"add": REJECTED_LABEL}]})
        note = tr("Propozycja odrzucona.")
        if reason:
            note += "\n" + tr("Powód: {reason}").format(reason=reason)
        self._comment(item.key, note, actor)
        self.service.refresh(item.key)
        reply = tr("Odrzucone: {item}. Zadanie zamknięte z etykietą „odrzucone”: zostaje w Jirze, bot go nie pokazuje.").format(
            item=label
        )
        notify: list[Outgoing] = []
        if self._proposer(item):
            info = tr("Twoja propozycja {item} została odrzucona.").format(item=label)
            if reason:
                info += " " + tr("Powód: {reason}").format(reason=escape(reason))
            notify = self._notify(actor, [author], info)
            if notify:
                reply += " " + tr("{name} dostanie o tym wiadomość.").format(name=author)
        elif author:
            reply += " " + tr("{name} nie ma w konfiguracji bota, więc wiadomości nie będzie.").format(name=escape(author))
        return Result(reply, notify)

    def urlop(self, actor: Actor, start: str, end: str, who: str | None = None) -> Result:
        if not actor.known:
            raise ActionError(tr("Urlop mogą zgłaszać osoby z zespołu wpisane w konfiguracji bota."))
        name = actor.name
        if who and who.strip():
            target = self.people.find(who)
            if not target:
                raise ActionError(tr("Nie znam tej osoby."))
            if target != actor.name and not self.people.is_coordinator(actor.name):
                raise ActionError(tr("Urlop dla innej osoby może ustawić tylko koordynacja."))
            name = target
        try:
            first, last = parse_date_pl(start), parse_date_pl(end)
        except ValueError:
            raise ActionError(tr("Daty w formacie DD/MM/RRRR, np. /urlop 21/12/2026 31/12/2026.")) from None
        if last < first:
            raise ActionError(tr("Koniec urlopu jest przed początkiem."))
        self.service.store.add_vacation(name, first, last)
        return Result(tr("Przypomnienia dla: {name} wstrzymane od {start} do {end}.").format(
            name=name, start=fmt_date(first), end=fmt_date(last)
        ))

    # --- odczyt -------------------------------------------------------------------

    def moje(self, actor: Actor, scope: str = "miesiac") -> Result:
        if not actor.known:
            raise ActionError(tr("Nie ma Cię jeszcze w konfiguracji bota – napisz do koordynacji."))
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
        label = {"tydzien": N_("w tym tygodniu"), "miesiac": N_("w tym miesiącu"), "wszystko": N_("wszystko")}.get(scope, scope)
        lines = [tr("Twoje pozycje ({scope}):").format(scope=tr(label))]

        def line(item: Item) -> str:
            overdue = tr(" **po terminie**") if item.due and item.due < today else ""
            return tr("• {item} – do {date}, {status}{overdue}").format(
                item=self.service.fmt.label(item, 70), date=fmt_date(item.due), status=STATUS_NAMES[item.status], overdue=overdue
            )

        if own:
            lines.append(tr("**Odpowiadasz:**"))
            for item in sorted(own, key=order):
                lines.append(line(item))
                subtasks = [
                    s for s in self.items.values() if s.parent_key == item.key and s.kind == "subtask" and not s.obsolete
                ]
                if subtasks:
                    left = [s.plan_id.split("/")[-1] if s.plan_id else s.key for s in subtasks if not s.done]
                    lines.append(tr("  podzadania: {done}/{total} gotowe; otwarte: {open}").format(
                        done=len(subtasks) - len(left), total=len(subtasks), open=", ".join(left) or "–"
                    ))
        own_subtasks = [
            s for s in self.items.values()
            if s.kind == "subtask" and not s.done and name in self.people.responsible(s, self.items)
            and self.items.get(s.parent_key or "") not in own
        ]
        if own_subtasks:
            refs = ", ".join(self.service.fmt.ref(s) for s in sorted(own_subtasks, key=lambda s: s.ref))
            lines.append(tr("**Podzadania:** {refs}").format(refs=refs))
        if helping:
            lines.append(tr("**Wspierasz:**"))
            lines += [line(i) for i in sorted(helping, key=order)]
        if decisions:
            lines.append(tr("**Decyzje:**"))
            lines += [line(i) for i in sorted(decisions, key=order)]
        if len(lines) == 1:
            lines.append(tr("Nic otwartego w tym zakresie."))
        return Result("\n".join(lines))

    def zadanie(self, ref: str) -> Result:
        item = self.find(ref)
        fmt = self.service.fmt
        people = self.people
        lines = [f"{fmt.label(item, 150)} ({item.key}, {KIND_NAMES.get(item.kind, N_('element'))})"]
        lines.append(tr("Status: {status}").format(status=STATUS_NAMES[item.shown_status]))
        epic = self.items.get(item.parent_key or "")
        if epic:
            lines.append(tr("Nadrzędne: {item}").format(item=fmt.label(epic, 80)))
        lines.append(tr("Odpowiada: {names}").format(names=people.public_names(self.owners(item))))
        support = people.support(item)
        if support:
            lines.append(tr("Wsparcie: {names}").format(names=people.public_names(support)))
        if item.start or item.due:
            lines.append(tr("Okno: {start} – {end}").format(start=fmt_date(item.start), end=fmt_date(item.due)))
        if item.labels:
            lines.append(tr("Etykiety: {labels}").format(labels=", ".join(escape(x) for x in item.labels)))

        def refs(keys: list[str]) -> str:
            return ", ".join(f"{fmt.ref(self.items[k])} ({STATUS_NAMES[self.items[k].shown_status]})" for k in keys if k in self.items)

        if item.blocked_by:
            lines.append(tr("Zależy od: {refs}").format(refs=refs(item.blocked_by)))
        if item.blocks:
            lines.append(tr("Blokuje: {refs}").format(refs=refs(item.blocks)))
        if item.relates:
            lines.append(tr("Powiązane: {refs}").format(refs=refs(item.relates)))
        subtasks = sorted((s for s in self.items.values() if s.parent_key == item.key and s.kind == "subtask"), key=lambda s: s.ref)
        if subtasks:
            lines.append(tr("Podzadania:"))
            lines += [f"• {fmt.label(s, 60)} – {STATUS_NAMES[s.shown_status]}" for s in subtasks]
        if item.description:
            if is_forbidden(item.description):
                lines.append(tr("Opis: (zobacz w Jirze)"))
            else:
                text = item.description.strip()
                if len(text) > 900:
                    text = text[:899].rstrip() + "…"
                lines.append(tr("Opis:\n{text}").format(text=text.replace("@", "@" + chr(0x200B))))
        return Result("\n".join(lines))

    def ustalenia(self) -> Result:
        today = self.service.today()
        open_ones = [i for i in self.items.values() if self.service.rules.open_decision(i)]
        if not open_ones:
            return Result(tr("Brak otwartych decyzji."))
        lines = [tr("Otwarte decyzje (U – zespół, A – partner, S – do sprawdzenia, Z – do potwierdzenia):")]
        for item in sorted(open_ones, key=lambda i: (i.due or date.max, i.ref)):
            who = self.people.public_names(self.people.decision_people(item, self.items))
            due = tr("termin {date}").format(date=fmt_date(item.due)) if item.due else tr("bez terminu")
            late = tr(" **po terminie**") if item.due and item.due < today else ""
            lines.append(f"• {self.service.fmt.label(item, 70)} – {due}, {who}{late}")
        return Result("\n".join(lines))

    def ustalone(self, query: str | None = None) -> Result:
        def fold(value: str) -> str:
            return value.lower().translate(str.maketrans("ąćęłńóśźż", "acelnoszz"))

        done = [i for i in self.items.values() if i.kind == "decision" and i.done and not i.obsolete]
        if query and query.strip():
            wanted = fold(query.strip())
            done = [i for i in done if wanted in fold(f"{i.summary}\n{i.description}")]
        if not done:
            return Result(tr("Nie znalazłem takich ustaleń."))

        def number(item: Item) -> tuple:
            match = re.match(r"([ZUAS])(\d+)", item.plan_id or "")
            return (match.group(1), int(match.group(2))) if match else ("~", 0)

        done.sort(key=number)
        lines = [tr("Ustalenia ({count}):").format(count=len(done))]
        lines += [f"• {self.service.fmt.label(i, 80)}" for i in done[:25]]
        if len(done) > 25:
            lines.append(tr("…i jeszcze {count} – zawęź: /ustalone <słowo>.").format(count=len(done) - 25))
        return Result("\n".join(lines))

    def plan(self) -> Result:
        jira = self.service.cfg.jira
        if jira.board_id:
            base = f"{jira.site}/jira/software/projects/{jira.project_key}/boards/{jira.board_id}"
            return Result(tr("Tablica: <{url}>\nOś czasu: <{url}/timeline>").format(url=base))
        return Result(tr("Projekt w Jirze: <{url}>").format(url=f"{jira.site}/browse/{jira.project_key}"))

    def podsumowanie(self, scope: str = "tydzien") -> Result:
        today = self.service.today()
        reports = self.service.reports
        if scope == "miesiac":
            return Result(reports.monthly_overview(today, self.items))
        public, _ = reports.weekly_summary(today, self.items, self.service.baseline_done())
        return Result(f"{reports.weekly_overview(today, self.items)}\n\n{public}")

    def pomoc(self, *, admin: bool = False, ai: bool = False) -> Result:
        lines = [tr(line) for line in (
            N_("Komendy Męczydupka:"),
            N_("/moje [tydzien|miesiac|wszystko] – moje zadania i decyzje"),
            N_("/zadanie <ID> – szczegóły"),
            N_("/wtoku, /zrobione <ID> [komentarz], /blokada <ID> <opis>, /odblokuj <ID>"),
            N_("/nieaktualne <ID> <powód> – straciło sens: zamknięte, ale nie liczone jako zrobione"),
            N_("/przesun <ID> <MM/RRRR> <powód> – prośba o inny termin"),
            N_("/pomysl <tekst> – pomysł do Jiry · /dodaj <tytuł> [epik] [opis] [termin] – nowe zadanie"),
            N_("/akceptuj <klucz> <osoba> [MM/RRRR–MM/RRRR] – akceptacja nowego zadania (każdy z zespołu)"),
            N_("/ustalenia – otwarte decyzje · /ustalone [szukaj] – ustalenia"),
            N_("/podsumowanie [tydzien|miesiac] · /urlop <od> <do> · /plan · /pomoc"),
        )]
        if ai:
            lines.append(tr("/zapytaj <pytanie> · /podpowiedz <ID> – odpowiedzi AI (lokalnie na serwerze)"))
        if admin:
            lines.append(tr(
                "Admin: /mdk-status, /mdk-sync, /mdk-podglad <dni>, /mdk-oglos, /mdk-tryb, /mdk-reindeks [nowe:zatwierdz]"
            ))
        return Result("\n".join(lines))

    def oglos(self) -> Result:
        text = self.service.announcement()
        if not text:
            return Result(tr("Brak zmian do ogłoszenia (raport zmian powstaje codziennie o {time}).").format(
                time=self.service.cfg.schedule.plan_changes_report
            ))
        return Result(tr("Ogłoszenie wysłane na kanał."), [Outgoing(CHANNEL, text)])
