"""Ekran Zadania: przegląd zadań i decyzji z danych Jiry, które bot już ma, kolejka „do akceptacji” i szybkie akcje.

Panel niczego w Jirze nie zmienia sam: akcje idą prośbą `task` do bota (te same funkcje co /zrobione, /wtoku,
/blokada, /odblokuj, /nieaktualne, /przesun, /akceptuj), w imieniu koordynacji, z loginem w komentarzu Jiry i wpisem w dzienniku.
Propozycję z /dodaj można też odrzucić (osobna strona potwierdzenia): bot zamyka ją z etykietą „odrzucone” i przestaje
ją pokazywać. Nic się nie usuwa. Bez godzin, estymacji i budżetu – tylko kto, co i w jakim oknie.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from ..actions import ActionError, parse_month, parse_window
from ..bridge import TASK_ACTIONS
from ..config import Config
from ..content_filter import is_forbidden
from ..model import ACCEPT_LABEL, Item, proposal_author
from ..people import People
from .common import checked_form, client_ip, lang, panel, render, require_user
from .i18n import translator
from .web_helpers import request_box

router = APIRouter()

KINDS = ("task", "subtask", "decision")
SHIFT_LABEL = "prosba-o-przesuniecie"
STATUS_ORDER = ("todo", "in_progress", "blocked", "done", "obsolete")  # „obsolete”: Gotowe z etykietą „nieaktualne”
MAX_TEXT = 500


@dataclass
class Row:
    item: Item
    owners: list[str]
    support: list[str]
    leader: str
    area: str | None
    overdue: bool
    to_accept: bool
    shift_requested: bool
    people: list[str] = field(default_factory=list)  # imiona z config (do filtra), bez nazw publicznych
    author: str | None = None  # kto dodał propozycję przez /dodaj (imię z config po ID Discorda albo nazwa gościa)
    proposer: str | None = None  # to samo do wyświetlenia (koordynacja jako „koordynacja”)

    @property
    def key(self) -> str:
        return self.item.key


def build_rows(people: People, items: dict[str, Item], today: date, coordination: str) -> list[Row]:
    """coordination = jak pisać o koordynacji (w języku panelu); koordynacja nie dostaje zadań."""
    name = lambda n: coordination if people.is_coordinator(n) else n  # noqa: E731
    rows = []
    for item in items.values():
        if item.kind not in KINDS:
            continue
        to_accept = ACCEPT_LABEL in item.labels and not item.done
        author = proposal_author(item.description) if to_accept else None
        owners = people.decision_people(item, items) if item.kind == "decision" else people.responsible(item, items)
        support = people.support(item)
        # przy decyzjach decision_people zawiera też „Wsparcie” – w panelu każda osoba tylko w jednej kolumnie
        owners = [n for n in owners if n not in support] or owners
        rows.append(Row(
            item=item,
            owners=[name(n) for n in owners],
            support=[name(n) for n in support],
            leader=name(people.leader(item, items)),
            area=people.code_of(item, items),
            overdue=bool(item.due and item.due < today and not item.done),
            to_accept=to_accept,
            shift_requested=SHIFT_LABEL in item.labels and not item.done,
            people=list(dict.fromkeys(owners + support)),
            author=author,
            proposer=name(author) if author else None,
        ))
    rows.sort(key=lambda r: (r.item.done, r.item.due or date.max, r.item.ref))
    return rows


def counts(rows: list[Row]) -> dict[str, int]:
    open_rows = [r for r in rows if not r.item.done]
    return {
        "open": len(open_rows),
        "overdue": sum(r.overdue for r in open_rows),
        "blocked": sum(r.item.status == "blocked" for r in open_rows),
        "accept": sum(r.to_accept for r in open_rows),
        "shift": sum(r.shift_requested for r in open_rows),
    }


@dataclass
class Filters:
    status: str = ""  # "" = otwarte
    person: str = ""
    area: str = ""
    kind: str = ""  # "" = wszystkie, task, decision
    flag: str = ""  # overdue | blocked | accept | shift
    q: str = ""

    @classmethod
    def from_query(cls, query) -> "Filters":
        get = lambda name, size=40: str(query.get(name, "")).strip()[:size]  # noqa: E731
        status = get("status")
        kind = get("typ")
        flag = get("flaga")
        return cls(
            status=status if status in STATUS_ORDER + ("all",) else "",
            person=get("osoba"),
            area=get("obszar").upper(),
            kind=kind if kind in ("task", "decision") else "",
            flag=flag if flag in ("overdue", "blocked", "accept", "shift") else "",
            q=get("q", 80),
        )

    @property
    def active(self) -> bool:
        return any((self.status, self.person, self.area, self.kind, self.flag, self.q))

    def match(self, row: Row) -> bool:
        item = row.item
        if self.status == "" and item.done:
            return False
        if self.status not in ("", "all") and item.shown_status != self.status:
            return False
        if self.person and self.person not in row.people:
            return False
        if self.area and (row.area or "") != self.area:
            return False
        if self.kind == "task" and item.kind == "decision":
            return False
        if self.kind == "decision" and item.kind != "decision":
            return False
        if self.flag == "overdue" and not row.overdue:
            return False
        if self.flag == "blocked" and item.status != "blocked":
            return False
        if self.flag == "accept" and not row.to_accept:
            return False
        if self.flag == "shift" and not row.shift_requested:
            return False
        if self.q:
            wanted = self.q.lower()
            if wanted not in item.ref.lower() and wanted not in item.key.lower() and wanted not in item.summary.lower():
                return False
        return True


def context(request: Request, cfg: Config | None) -> tuple[People | None, list[Row]]:
    st = panel(request)
    if cfg is None:
        return None, []
    people = People(cfg, st.plan())
    return people, build_rows(people, st.items(), st.now().date(), translator(lang(request))("coordination"))


def jira_link(cfg: Config | None, key: str) -> str | None:
    if not cfg or not cfg.jira.site:
        return None
    return f"{cfg.jira.site.rstrip('/')}/browse/{key}"


# --- ekrany ----------------------------------------------------------------------------------


def list_page(request: Request, errors: list[str] | None = None):
    st = panel(request)
    cfg = st.config()[0]
    people, rows = context(request, cfg)
    t = translator(lang(request))
    filters = Filters.from_query(request.query_params)
    shown = [r for r in rows if filters.match(r)]
    accept = [r for r in rows if r.to_accept]
    return render(
        request, "tasks.html", status_code=400 if errors else 200,
        cfg=cfg, rows=shown, total=len(rows), counts=counts(rows), filters=filters, accept=accept,
        team=people.team() if people else [], names=[(n, t("coordination") if people.is_coordinator(n) else n) for n in cfg.people] if people else [],
        areas=sorted({r.area for r in rows if r.area}), synced=st.items_synced(),
        box=request_box(st, request, "task") if request.query_params.get("prosba") else None, errors=errors,
    )


def detail_page(request: Request, key: str, errors: list[str] | None = None):
    st = panel(request)
    cfg = st.config()[0]
    people, rows = context(request, cfg)
    row = next((r for r in rows if r.key.lower() == key.lower()), None)
    if row is None:
        return render(request, "message.html", status_code=404, level="warn", key="task_missing", back="/zadania", back_key="nav_tasks")
    items = st.items()
    links = {
        "blocked_by": [items[k] for k in row.item.blocked_by if k in items],
        "blocks": [items[k] for k in row.item.blocks if k in items],
    }
    return render(
        request, "task.html", status_code=400 if errors else 200,
        cfg=cfg, row=row, item=row.item, links=links, parent=items.get(row.item.parent_key or ""),
        jira=jira_link(cfg, row.key), team=people.team() if people else [],
        box=request_box(st, request, "task") if request.query_params.get("prosba") else None, errors=errors,
    )


@router.get("/zadania", response_class=HTMLResponse)
async def tasks_page(request: Request, user: dict = Depends(require_user)):
    return list_page(request)


def reject_note(people: People, cfg: Config, row: Row, t) -> str:
    """Kto dostanie wiadomość o odrzuceniu – tak samo liczy bot (Actions.odrzuc)."""
    author = row.author
    if not author:
        return t("reject_who_unknown")
    if author not in cfg.people:
        return t("reject_guest", name=author)
    if people.is_coordinator(author):  # odrzuca koordynacja (panel), a sobie samej bot nie pisze
        return t("reject_quiet")
    if not cfg.people[author].discord_id:
        return t("reject_no_discord", name=author)
    return t("reject_notify", name=author)


def reject_page(request: Request, key: str, errors: list[str] | None = None, reason: str = ""):
    """Potwierdzenie odrzucenia propozycji z /dodaj: co się stanie, kto dostanie wiadomość, pole „Powód”."""
    st = panel(request)
    cfg = st.config()[0]
    people, rows = context(request, cfg)
    row = next((r for r in rows if r.key.lower() == key.lower()), None)
    if row is None or people is None or cfg is None:
        return render(request, "message.html", status_code=404, level="warn", key="task_missing", back="/zadania", back_key="nav_tasks")
    if not row.to_accept:
        return render(request, "message.html", status_code=409, level="warn", key="err_not_accept", back="/zadania", back_key="nav_tasks")
    t = translator(lang(request))
    return render(
        request, "task_reject.html", status_code=400 if errors else 200,
        row=row, item=row.item, note=reject_note(people, cfg, row, t), reason=reason, errors=errors,
    )


@router.get("/zadania/{key}", response_class=HTMLResponse)
async def task_page(key: str, request: Request, user: dict = Depends(require_user)):
    return detail_page(request, key)


@router.get("/zadania/{key}/odrzuc", response_class=HTMLResponse)
async def task_reject_page(key: str, request: Request, user: dict = Depends(require_user)):
    return reject_page(request, key)


# --- akcje -----------------------------------------------------------------------------------


def _month_ok(value: str) -> bool:
    try:
        parse_month(value)
        return True
    except ActionError:
        return False


def _window_ok(value: str) -> bool:
    try:
        parse_window(value)
        return True
    except ActionError:
        return False


def validate(action: str, form, row: Row, team: list[str], t) -> tuple[dict, list[str]]:
    """Sprawdzenie przed wysłaniem prośby – bot i tak sprawdza wszystko jeszcze raz (te same zasady co komendy)."""
    errors: list[str] = []
    text = lambda name: " ".join(str(form.get(name, "")).split())[:MAX_TEXT]  # noqa: E731
    args: dict = {"action": action, "ref": row.key}
    item = row.item
    if action not in TASK_ACTIONS:
        return args, [t("err_action")]
    if item.obsolete:
        if action != "in_progress":  # z nieaktualnego można tylko wrócić do pracy
            errors.append(t("task_is_obsolete"))
    elif item.done and action not in ("accept", "obsolete"):
        errors.append(t("err_task_done"))
    if action == "done":
        args["comment"] = text("comment")
    elif action == "in_progress":
        if item.status == "in_progress":
            errors.append(t("err_already", status=t("ts_in_progress")))
    elif action in ("blocked", "obsolete"):
        args["reason"] = text("reason")
        if not args["reason"]:
            errors.append(t("err_reason"))
    elif action == "unblock":
        if item.status != "blocked":
            errors.append(t("err_not_blocked"))
    elif action == "move":
        args["month"], args["reason"] = text("month"), text("reason")
        if not _month_ok(args["month"]):
            errors.append(t("err_month"))
        if not args["reason"]:
            errors.append(t("err_reason"))
    elif action == "reject":
        args["reason"] = text("reason")
        if not row.to_accept:
            errors.append(t("err_not_accept"))
    elif action == "accept":
        args["person"], args["window"] = text("person"), text("window")
        if not row.to_accept:
            errors.append(t("err_not_accept"))
        if args["person"] not in team:
            errors.append(t("err_person"))
        if args["window"] and not _window_ok(args["window"]):
            errors.append(t("err_window_month"))
        if not args["window"] and not item.due:
            errors.append(t("err_window_needed"))
    if any(is_forbidden(v) for k, v in args.items() if k in ("comment", "reason")):
        errors.append(t("err_forbidden"))
    return args, errors


@router.post("/zadania/akcja")
async def task_action(request: Request, user: dict = Depends(require_user)):
    form = await checked_form(request, user)
    st = panel(request)
    cfg = st.config()[0]
    t = translator(lang(request))
    people, rows = context(request, cfg)
    key = str(form.get("key", ""))
    action = str(form.get("action", ""))
    row = next((r for r in rows if r.key == key), None)
    if row is None or people is None:
        return RedirectResponse("/zadania", status_code=303)
    # po odrzuceniu karty zadania już nie ma (bot przestaje je pokazywać), więc wynik widać na liście
    back = "/zadania" if form.get("back") == "list" or action == "reject" else f"/zadania/{row.key}"
    if action == "reject" and form.get("confirmed") != "1":  # bez potwierdzenia: najpierw strona potwierdzenia
        return reject_page(request, key)
    args, errors = validate(action, form, row, people.team(), t)
    if errors:
        if action == "reject":
            return reject_page(request, key, errors, reason=args.get("reason", ""))
        return list_page(request, errors) if back == "/zadania" else detail_page(request, key, errors)
    request_id = st.ask_bot("task", args, login=user["login"], ip=client_ip(request))
    return RedirectResponse(f"{back}?prosba={request_id}", status_code=303)
