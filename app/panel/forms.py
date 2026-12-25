"""Ekrany z edycją config.yaml: Harmonogram, Przypomnienia, Osoby i liderzy, AI, ustawienia Jiry.

Każdy ekran: wartości z config (GET) albo z formularza (błąd – nic nie ginie), zmiany jako lista
(ścieżka → wartość), zapis przez PanelState.save_config (walidacja jak w bocie, wersja, dziennik).
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any, Callable

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from starlette.datastructures import FormData

from ..bridge import restart_changes
from ..calendar_pl import WorkCalendar
from ..config import COORDINATOR_ROLE, Config, PLACEHOLDER, WEEKDAYS, parse_time
from . import schedule_info
from .common import checked_form, client_ip, lang, number, panel, render, require_user
from .configfile import SaveError
from .i18n import translator
from .web_helpers import request_box

router = APIRouter()

NAME_RE = re.compile(r"[\wĄĆĘŁŃÓŚŹŻąćęłńóśźż][\w .\-ĄĆĘŁŃÓŚŹŻąćęłńóśźż]{0,39}")
CODE_RE = re.compile(r"[A-Z][A-Z0-9]{0,9}")
JIRA_RE = re.compile(r"[A-Za-z0-9:_\-]{3,128}")
KEEP_ALIVE_RE = re.compile(r"(\d{1,4}[smh]|0|-1)")
DAYS = list(WEEKDAYS)


class Errors(list):
    def __init__(self, t: Callable[..., str]):
        super().__init__()
        self.t = t

    def add(self, key: str, **values: Any) -> None:
        self.append(self.t(key, **values))


def _clean(value: Any) -> str:
    text = "" if value is None else str(value)
    return "" if PLACEHOLDER in text else text.strip()


def _time(errors: Errors, label: str, value: str) -> str:
    try:
        return parse_time(value).strftime("%H:%M")
    except ValueError:
        errors.add("err_time", label=label)
        return value


def _int(errors: Errors, label: str, value: Any, lo: int, hi: int) -> int:
    try:
        number = int(str(value).strip())
    except ValueError:
        number = lo - 1
    if not lo <= number <= hi:
        errors.add("err_int", label=label, lo=lo, hi=hi)
    return number


def _int_list(errors: Errors, label: str, value: str) -> list[int]:
    parts = [p.strip() for p in str(value).replace(";", ",").split(",") if p.strip()]
    try:
        numbers = [int(p) for p in parts]
    except ValueError:
        errors.add("err_list", label=label)
        return []
    if any(n < 0 or n > 365 for n in numbers):
        errors.add("err_list", label=label)
    return sorted(set(numbers), reverse=True)


def _weekly(value: str | None) -> tuple[str, str]:
    day, _, at = (value or "").partition(" ")
    return (day.upper() if day.upper() in WEEKDAYS else "MON"), (at or "")


def _flag(form: FormData, name: str) -> bool:
    return form.get(name) == "1"


def _restart_note(t, before: Config | None, after: Config | None) -> str | None:
    if before is None or after is None:
        return None
    keys = restart_changes(before, after)
    return ",".join(keys) if keys else None


def save_and_redirect(request: Request, user: dict, form: FormData, changes: list, note: str, path: str, render_error):
    """Zapis zmian; błąd → ta sama strona z wartościami z formularza i komunikatem (400)."""
    st = panel(request)
    before = st.config()[0]
    try:
        saved = st.save_config(changes, login=user["login"], ip=client_ip(request), note=note, expected=form.get("wersja"))
    except SaveError as exc:
        return render_error([str(exc)])
    if not saved.changed:
        return RedirectResponse(f"{path}?ok=none", status_code=303)
    keys = _restart_note(None, before, st.config()[0])
    suffix = f"?ok=restart&keys={keys}" if keys else "?ok=saved"
    return RedirectResponse(f"{path}{suffix}", status_code=303)


def notice_of(request: Request, t) -> str | None:
    ok = request.query_params.get("ok")
    if ok == "saved":
        return t("saved")
    if ok == "none":
        return t("no_changes")
    if ok == "restart":
        return t("saved_restart", keys=request.query_params.get("keys", "")[:300])
    return None


def page(request: Request, template: str, *, values: dict, errors: list | None = None, **context):
    st = panel(request)
    cfg, error, _, current = st.config()
    t = translator(lang(request))
    return render(
        request, template, status_code=400 if errors else 200, cfg=cfg, values=values, digest=current,
        errors=errors, notice=None if errors else notice_of(request, t), now=st.now(), **context,
    )


# --- Harmonogram ---------------------------------------------------------------------------


def schedule_values(cfg: Config) -> dict:
    s = cfg.schedule
    start, _, end = s.working_hours.partition("-")
    overview_day, overview_time = _weekly(s.weekly_overview)
    summary_day, summary_time = _weekly(s.weekly_summary)
    meeting_day, meeting_time = _weekly(s.team_meeting)
    return {
        "win_from": start, "win_to": end,
        "overview_on": bool(s.weekly_overview), "overview_day": overview_day, "overview_time": overview_time or "08:30",
        "daily_on": bool(s.daily_digest), "daily_time": s.daily_digest or "09:00",
        "summary_day": summary_day, "summary_time": summary_time,
        "changes_time": s.plan_changes_report,
        "meeting_on": bool(s.team_meeting), "meeting_day": meeting_day if s.team_meeting else "TUE",
        "meeting_time": meeting_time or "17:00", "brief_before": s.meeting_brief_before,
        "holidays_country": s.holidays_country,
    }


def schedule_form(form: FormData) -> dict:
    get = lambda k: str(form.get(k, "")).strip()  # noqa: E731
    return {
        "win_from": get("win_from"), "win_to": get("win_to"),
        "overview_on": _flag(form, "overview_on"), "overview_day": get("overview_day"), "overview_time": get("overview_time"),
        "daily_on": _flag(form, "daily_on"), "daily_time": get("daily_time"),
        "summary_day": get("summary_day"), "summary_time": get("summary_time"),
        "changes_time": get("changes_time"),
        "meeting_on": _flag(form, "meeting_on"), "meeting_day": get("meeting_day"), "meeting_time": get("meeting_time"),
        "brief_before": get("brief_before"), "holidays_country": get("holidays_country").upper(),
    }


def schedule_changes(v: dict, t) -> tuple[list, Errors]:
    errors = Errors(t)
    start = _time(errors, t("window") + " – " + t("from"), v["win_from"])
    end = _time(errors, t("window") + " – " + t("to"), v["win_to"])
    if not errors and start >= end:
        errors.add("err_window")
    for key in ("overview_day", "summary_day", "meeting_day"):
        if v[key] not in DAYS:
            v[key] = "MON"
    overview = f"{v['overview_day']} {_time(errors, t('overview_weekly'), v['overview_time'])}" if v["overview_on"] else ""
    daily = _time(errors, t("daily"), v["daily_time"]) if v["daily_on"] else ""
    summary = f"{v['summary_day']} {_time(errors, t('summary'), v['summary_time'])}"
    changes_at = _time(errors, t("changes"), v["changes_time"])
    meeting = f"{v['meeting_day']} {_time(errors, t('meeting'), v['meeting_time'])}" if v["meeting_on"] else ""
    brief = _int(errors, t("brief_before"), v["brief_before"], 0, 600)
    country = v["holidays_country"]
    try:
        if not re.fullmatch(r"[A-Z]{2,3}", country):
            raise NotImplementedError(country)
        WorkCalendar(country)  # kod znany bibliotece holidays (ta sama co w bocie)
    except (NotImplementedError, KeyError):
        errors.add("err_country", code=country)
    changes = [
        (("schedule", "working_hours"), f"{start}-{end}"),
        (("schedule", "weekly_overview"), overview),
        (("schedule", "daily_digest"), daily),
        (("schedule", "weekly_summary"), summary),
        (("schedule", "plan_changes_report"), changes_at),
        (("schedule", "team_meeting"), meeting),
        (("schedule", "meeting_brief_before"), brief),
        (("schedule", "holidays_country"), country),
    ]
    return changes, errors


def schedule_next(request: Request, cfg: Config | None) -> dict:
    if cfg is None:
        return {}
    st = panel(request)
    return {kind: schedule_info.next_run(cfg, kind, st.now(), st.calendar(cfg)) for kind in schedule_info.KINDS}


@router.get("/harmonogram", response_class=HTMLResponse)
async def schedule_page(request: Request, user: dict = Depends(require_user)):
    cfg = panel(request).config()[0]
    values = schedule_values(cfg) if cfg else {}
    return page(request, "schedule.html", values=values, next=schedule_next(request, cfg))


@router.post("/harmonogram")
async def schedule_save(request: Request, user: dict = Depends(require_user)):
    form = await checked_form(request, user)
    t = translator(lang(request))
    values = schedule_form(form)
    changes, errors = schedule_changes(values, t)
    cfg = panel(request).config()[0]

    def error_page(messages):
        return page(request, "schedule.html", values=values, errors=messages, next=schedule_next(request, cfg))

    if errors:
        return error_page(errors)
    return save_and_redirect(request, user, form, changes, "harmonogram", "/harmonogram", error_page)


# --- Przypomnienia --------------------------------------------------------------------------

REMINDER_LISTS = (
    "task_before_due_days", "task_before_due_workdays", "task_before_start_workdays",
    "decision_before_days", "decision_before_workdays", "token_expiry_days",
)
REMINDER_INTS = ("overdue_leader_after_workdays", "overdue_coordinator_after_workdays")


def reminder_values(cfg: Config) -> dict:
    r = cfg.reminders
    values: dict[str, Any] = {key: ", ".join(str(n) for n in getattr(r, key)) for key in REMINDER_LISTS}
    values |= {key: getattr(r, key) for key in REMINDER_INTS}
    values |= {
        "coord_reminders": cfg.coordinator_messages.reminders,
        "coord_reports": cfg.coordinator_messages.team_reports,
        "public_overdue": cfg.public_overdue_details,
    }
    return values


@router.get("/przypomnienia", response_class=HTMLResponse)
async def reminders_page(request: Request, user: dict = Depends(require_user)):
    cfg = panel(request).config()[0]
    return page(request, "reminders.html", values=reminder_values(cfg) if cfg else {})


@router.post("/przypomnienia")
async def reminders_save(request: Request, user: dict = Depends(require_user)):
    form = await checked_form(request, user)
    t = translator(lang(request))
    errors = Errors(t)
    values: dict[str, Any] = {key: str(form.get(key, "")) for key in REMINDER_LISTS + REMINDER_INTS}
    values |= {key: _flag(form, key) for key in ("coord_reminders", "coord_reports", "public_overdue")}
    changes: list = [(("reminders", key), _int_list(errors, t(key), values[key])) for key in REMINDER_LISTS]
    changes += [(("reminders", key), _int(errors, t(key), values[key], 0, 365)) for key in REMINDER_INTS]
    changes += [
        (("coordinator_messages", "reminders"), values["coord_reminders"]),
        (("coordinator_messages", "team_reports"), values["coord_reports"]),
        (("public_overdue_details",), values["public_overdue"]),
    ]

    def error_page(messages):
        return page(request, "reminders.html", values=values, errors=messages)

    if errors:
        return error_page(errors)
    return save_and_redirect(request, user, form, changes, "przypomnienia", "/przypomnienia", error_page)


# --- Osoby i liderzy ------------------------------------------------------------------------------


def people_values(cfg: Config) -> dict:
    rows = [
        {
            "name": name, "coord": p.role == COORDINATOR_ROLE, "assign": p.assign_tasks,
            "jira": _clean(p.jira_account_id), "discord": str(p.discord_id or ""), "remove": False,
        }
        for name, p in cfg.people.items()
    ]
    leaders = [{"code": code, "leader": leader, "remove": False} for code, leader in cfg.leaders.items()]
    return {"rows": rows, "leaders": leaders, "new": {"name": "", "jira": "", "discord": "", "assign": True},
            "new_leader": {"code": "", "leader": ""}}


def people_form(form: FormData) -> dict:
    get = lambda k: str(form.get(k, "")).strip()  # noqa: E731
    count = number(get("p-count")) or 0
    coord = get("coord")
    rows = [
        {
            "name": get(f"p-{i}-name"), "coord": coord == str(i), "assign": _flag(form, f"p-{i}-assign"),
            "jira": get(f"p-{i}-jira"), "discord": get(f"p-{i}-discord"), "remove": _flag(form, f"p-{i}-remove"),
        }
        for i in range(min(count, 100))
    ]
    leader_count = number(get("l-count")) or 0
    leaders = [
        {"code": get(f"l-{i}-code").upper(), "leader": get(f"l-{i}-leader"), "remove": _flag(form, f"l-{i}-remove")}
        for i in range(min(leader_count, 100))
    ]
    new = {"name": get("p-new-name"), "jira": get("p-new-jira"), "discord": get("p-new-discord"),
           "assign": _flag(form, "p-new-assign"), "coord": coord == "new"}
    new_leader = {"code": get("l-new-code").upper(), "leader": get("l-new-leader")}
    return {"rows": rows, "leaders": leaders, "new": new, "new_leader": new_leader}


def people_changes(v: dict, t) -> tuple[list, Errors]:
    errors = Errors(t)
    rows = [r for r in v["rows"] if not r["remove"]]
    if v["new"]["name"]:
        rows.append({**v["new"], "remove": False})
    people: dict[str, dict] = {}
    for row in rows:
        name = row["name"]
        if not NAME_RE.fullmatch(name):
            errors.add("err_name", name=name)
            continue
        if name in people:
            errors.add("err_dup", name=name)
            continue
        if row["discord"] and not (row["discord"].isdigit() and len(row["discord"]) <= 25):
            errors.add("err_discord", name=name)
        if row["jira"] and not JIRA_RE.fullmatch(row["jira"]):
            errors.add("err_jira", name=name)
        person: dict[str, Any] = {}
        if row.get("coord"):
            person["role"] = COORDINATOR_ROLE
        if row.get("coord") or not row["assign"]:
            person["assign_tasks"] = bool(row["assign"]) and not row.get("coord")
        person["jira_account_id"] = row["jira"]
        person["discord_id"] = int(row["discord"]) if row["discord"].isdigit() else ""
        people[name] = person
    if sum(1 for p in people.values() if p.get("role") == COORDINATOR_ROLE) != 1:
        errors.add("err_coord")
    leaders: dict[str, str] = {}
    entries = [r for r in v["leaders"] if not r["remove"]]
    if v["new_leader"]["code"]:
        entries.append({**v["new_leader"], "remove": False})
    for entry in entries:
        if not CODE_RE.fullmatch(entry["code"]):
            errors.add("err_code", code=entry["code"])
            continue
        leaders[entry["code"]] = entry["leader"]
    return [(("people",), people), (("leaders",), leaders)], errors


def people_check(request: Request) -> dict | None:
    return request_box(panel(request), request, "check_people")


@router.get("/osoby", response_class=HTMLResponse)
async def people_page(request: Request, user: dict = Depends(require_user)):
    cfg = panel(request).config()[0]
    return page(request, "people.html", values=people_values(cfg) if cfg else {}, check=people_check(request))


@router.post("/osoby")
async def people_save(request: Request, user: dict = Depends(require_user)):
    form = await checked_form(request, user)
    t = translator(lang(request))
    values = people_form(form)
    changes, errors = people_changes(values, t)

    def error_page(messages):
        return page(request, "people.html", values=values, errors=messages, check=people_check(request))

    if errors:
        return error_page(errors)
    return save_and_redirect(request, user, form, changes, "osoby i liderzy", "/osoby", error_page)


# --- AI ---------------------------------------------------------------------------------------------


def ai_values(cfg: Config) -> dict:
    a = cfg.ai
    return {
        "enabled": a.enabled, "llm_model": a.llm_model, "embed_model": a.embed_model, "keep_alive": a.keep_alive,
        "per_day": a.questions_per_user_per_day, "keep_days": a.keep_questions_days,
        "exclude": "\n".join(a.exclude_name_patterns),
    }


def ai_page(request: Request, values: dict, errors: list | None = None):
    cfg = panel(request).config()[0]
    ollama = panel(request).ollama(cfg) if cfg else {"available": False, "models": [], "loaded": []}
    return page(request, "ai.html", values=values, errors=errors, ollama=ollama)


@router.get("/ai", response_class=HTMLResponse)
async def ai_get(request: Request, user: dict = Depends(require_user)):
    cfg = panel(request).config()[0]
    return ai_page(request, ai_values(cfg) if cfg else {})


@router.post("/ai")
async def ai_save(request: Request, user: dict = Depends(require_user)):
    form = await checked_form(request, user)
    t = translator(lang(request))
    errors = Errors(t)
    get = lambda k: str(form.get(k, "")).strip()  # noqa: E731
    values = {
        "enabled": _flag(form, "enabled"), "llm_model": get("llm_model"), "embed_model": get("embed_model"),
        "keep_alive": get("keep_alive"), "per_day": get("per_day"), "keep_days": get("keep_days"),
        "exclude": str(form.get("exclude", "")),
    }
    for key in ("llm_model", "embed_model"):
        if not values[key]:
            errors.add("err_text", label=t(key))
    if not KEEP_ALIVE_RE.fullmatch(values["keep_alive"]):
        errors.add("err_keep_alive", label=t("keep_alive"))
    patterns = [line.strip() for line in values["exclude"].splitlines() if line.strip()]
    changes = [
        (("ai", "enabled"), values["enabled"]),
        (("ai", "llm_model"), values["llm_model"]),
        (("ai", "embed_model"), values["embed_model"]),
        (("ai", "keep_alive"), values["keep_alive"]),
        (("ai", "questions_per_user_per_day"), _int(errors, t("per_day"), values["per_day"], 1, 500)),
        (("ai", "keep_questions_days"), _int(errors, t("keep_days"), values["keep_days"], 0, 3650)),
        (("ai", "exclude_name_patterns"), patterns),
    ]
    if errors:
        return ai_page(request, values, errors)
    return save_and_redirect(request, user, form, changes, "AI", "/ai", lambda m: ai_page(request, values, m))


# --- Połączenie z Jirą (ustawienia) -------------------------------------------------------------------

CUSTOM_NAMES = ("decision_type", "idea_type", "ideas_status", "blocked_status", "support_field")


def jira_values(cfg: Config) -> dict:
    j = cfg.jira
    return {
        "poll": j.poll_minutes, "board": str(j.board_id or ""),
        "token_expires": j.token_expires.isoformat() if j.token_expires else "",
        **{key: getattr(j.custom_names, key) for key in CUSTOM_NAMES},
    }


def jira_page(request: Request, values: dict, errors: list | None = None):
    st = panel(request)
    status = st.bot_status() or {}
    return page(
        request, "jira.html", values=values, errors=errors, status=status,
        box=request_box(st, request, "jira_test"),
    )


@router.get("/jira", response_class=HTMLResponse)
async def jira_get(request: Request, user: dict = Depends(require_user)):
    cfg = panel(request).config()[0]
    return jira_page(request, jira_values(cfg) if cfg else {})


@router.post("/jira")
async def jira_save(request: Request, user: dict = Depends(require_user)):
    form = await checked_form(request, user)
    t = translator(lang(request))
    errors = Errors(t)
    get = lambda k: str(form.get(k, "")).strip()  # noqa: E731
    values = {"poll": get("poll"), "board": get("board"), "token_expires": get("token_expires"),
              **{key: get(key) for key in CUSTOM_NAMES}}
    expires = ""
    if values["token_expires"]:
        try:
            expires = date.fromisoformat(values["token_expires"]).strftime("%d/%m/%Y")
        except ValueError:
            errors.add("err_date", label=t("token_expires"))
    board: Any = ""
    if values["board"]:
        board = _int(errors, t("board"), values["board"], 1, 10**9)
    changes: list = [
        (("jira", "poll_minutes"), _int(errors, t("poll"), values["poll"], 1, 1440)),
        (("jira", "board_id"), board),
        (("jira", "token_expires"), expires),
    ]
    for key in CUSTOM_NAMES:
        if not values[key]:
            errors.add("err_text", label=key)
        changes.append((("jira", "custom_names", key), values[key]))
    if errors:
        return jira_page(request, values, errors)
    return save_and_redirect(request, user, form, changes, "Jira", "/jira", lambda m: jira_page(request, values, m))
