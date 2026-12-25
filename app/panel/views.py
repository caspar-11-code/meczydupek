"""Ekrany panelu: Przegląd, prośby do bota, Podgląd, Baza wiedzy, Tryb, Historia i dziennik."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from ..config import parse_time
from ..i18n import LANGUAGES
from ..service import CHANNEL
from . import auth, schedule_info
from .common import checked_form, client_ip, lang, number, panel, render, require_user, safe_next
from .configfile import SaveError, diff
from .forms import notice_of, save_and_redirect
from .i18n import translator
from .tasks import context as task_context, counts as task_counts
from .web_helpers import relative_day, request_box, sync_state, token_info

router = APIRouter()

# Prośby, które można wysłać zwykłym przyciskiem (tryb – osobno, z potwierdzeniem hasłem).
BUTTON_REQUESTS = {"sync", "reindex", "preview", "check_people", "jira_test"}


@router.get("/", response_class=HTMLResponse)
async def overview(request: Request, user: dict = Depends(require_user)):
    st = panel(request)
    cfg, error, _, _ = st.config()
    status = st.bot_status() or {}
    now = st.now()
    _, rows = task_context(request, cfg)  # ekran Zadania – te same dane i liczby
    upcoming = schedule_info.upcoming(cfg, now, st.calendar(cfg)) if cfg else []
    return render(
        request, "overview.html",
        cfg=cfg, status=status, alive=st.bot_alive(status),
        token=token_info(cfg, now), sync=sync_state(cfg, status, now), task_counts=task_counts(rows) if rows else None,
        upcoming=[(u, *relative_day(u.when, now), bool(u.when and (u.when - now).total_seconds() < 86400)) for u in upcoming],
        requests=st.requests(8),
        box=request_box(st, request),
    )


@router.post("/prosba")
async def ask(request: Request, user: dict = Depends(require_user)):
    form = await checked_form(request, user)
    kind = str(form.get("kind", ""))
    back = safe_next(str(form.get("next", "/")))
    if kind not in BUTTON_REQUESTS:
        return RedirectResponse(back, status_code=303)
    args: dict = {}
    if kind == "reindex":
        args["approve"] = form.get("approve") == "1"
    if kind == "preview":
        try:
            args["days"] = max(1, min(31, int(str(form.get("days", "7")))))
        except ValueError:
            args["days"] = 7
    request_id = panel(request).ask_bot(kind, args, login=user["login"], ip=client_ip(request))
    joiner = "&" if "?" in back else "?"
    return RedirectResponse(f"{back}{joiner}prosba={request_id}", status_code=303)


# --- Podgląd ------------------------------------------------------------------------------------


@router.get("/podglad", response_class=HTMLResponse)
async def preview(request: Request, user: dict = Depends(require_user)):
    st = panel(request)
    box = request_box(st, request, "preview")
    entries = (box.get("result") or {}).get("entries", []) if box and box["status"] == "done" else []
    t = translator(lang(request))
    days: list[tuple[str, list[dict]]] = []
    for entry in entries:
        weekday = entry["weekday"]
        label = f"{t(f'wds_{weekday}') if isinstance(weekday, int) else weekday} {entry['day']}"
        if not days or days[-1][0] != label:
            days.append((label, []))
        days[-1][1].append(entry)
    recipients = sorted({e["to"] for e in entries}, key=lambda r: (r != CHANNEL, r))
    return render(request, "preview.html", box=box, days=days, recipients=recipients, channel=CHANNEL)


# --- Baza wiedzy ----------------------------------------------------------------------------------


@router.get("/baza-wiedzy", response_class=HTMLResponse)
async def knowledge(request: Request, user: dict = Depends(require_user)):
    st = panel(request)
    cfg = st.config()[0]
    status = st.bot_status() or {}
    return render(
        request, "knowledge.html", cfg=cfg, docs=st.documents(cfg) if cfg else None,
        ai_enabled=bool((status.get("ai") or {}).get("enabled")) or bool(cfg and cfg.ai.enabled),
        box=request_box(st, request, "reindex"),
    )


# --- Tryb -------------------------------------------------------------------------------------------


def reauth_ok(request: Request, user: dict, password: str, where: str) -> bool:
    """Ponowne podanie hasła przy akcjach wrażliwych; błędne liczy się do blokady logowania."""
    st = panel(request)
    ip, now = client_ip(request), st.now()
    if auth.locked_minutes(st.db, user["login"], ip, now):
        return False
    if auth.verify_password(st.db, user["login"], password):
        return True
    auth.record_attempt(st.db, user["login"], ip, False, now)
    st.db.log(now, user["login"], ip, "login_fail", {"where": where})
    return False


def mode_page(request: Request, *, errors: list | None = None, notice: str | None = None):
    st = panel(request)
    cfg, _, _, current = st.config()
    status = st.bot_status() or {}
    planned = cfg.live_from if cfg else None
    return render(
        request, "mode.html", status_code=400 if errors else 200, cfg=cfg, status=status, digest=current,
        planned=planned, errors=errors, notice=notice, box=request_box(st, request, "mode"),
    )


@router.get("/tryb", response_class=HTMLResponse)
async def mode(request: Request, user: dict = Depends(require_user)):
    t = translator(lang(request))
    notice = t("plan_saved") if request.query_params.get("ok") == "plan" else notice_of(request, t)
    return mode_page(request, notice=notice)


@router.post("/tryb/jezyk")
async def bot_language(request: Request, user: dict = Depends(require_user)):
    """Język bota (pl/en) – działa po restarcie bota, bo nazwy komend rejestruje się przy starcie."""
    form = await checked_form(request, user)
    wanted = str(form.get("language", ""))
    if wanted not in LANGUAGES:
        return RedirectResponse("/tryb", status_code=303)
    return save_and_redirect(
        request, user, form, [(("language",), wanted)], "język bota", "/tryb",
        lambda messages: mode_page(request, errors=messages),
    )


@router.post("/tryb")
async def mode_switch(request: Request, user: dict = Depends(require_user)):
    form = await checked_form(request, user)
    st = panel(request)
    t = translator(lang(request))
    wanted = str(form.get("mode", ""))
    if wanted not in ("shadow", "live"):
        return RedirectResponse("/tryb", status_code=303)
    if not reauth_ok(request, user, str(form.get("password", "")), "tryb"):
        return mode_page(request, errors=[t("wrong_password")])
    request_id = st.ask_bot("mode", {"mode": wanted}, login=user["login"], ip=client_ip(request))
    return RedirectResponse(f"/tryb?prosba={request_id}", status_code=303)


@router.post("/tryb/plan")
async def mode_plan(request: Request, user: dict = Depends(require_user)):
    form = await checked_form(request, user)
    st = panel(request)
    t = translator(lang(request))
    value = ""
    if form.get("clear") != "1":
        try:
            day = date.fromisoformat(str(form.get("date", "")))
            at = parse_time(str(form.get("time", "")))
        except ValueError:
            return mode_page(request, errors=[t("err_date", label=t("plan_live"))])
        value = f"{day:%d/%m/%Y} {at:%H:%M}"
    try:
        st.save_config(
            [(("live_from",), value)], login=user["login"], ip=client_ip(request), note="plan trybu live",
            expected=form.get("wersja"),
        )
    except SaveError as exc:
        return mode_page(request, errors=[str(exc)])
    return RedirectResponse("/tryb?ok=plan", status_code=303)


# --- Historia i dziennik ----------------------------------------------------------------------------


def colored(diff_text: str) -> list[tuple[str, str]]:
    lines = []
    for line in diff_text.splitlines():
        kind = "add" if line.startswith("+") and not line.startswith("+++") else (
            "del" if line.startswith("-") and not line.startswith("---") else "")
        lines.append((kind, line))
    return lines


def history_page(request: Request, *, errors: list | None = None, notice: str | None = None):
    st = panel(request)
    versions = st.db.versions(50)
    chosen = None
    wanted = number(request.query_params.get("wersja"))
    if wanted is not None:
        version = st.db.version(wanted)
        if version:
            previous = st.db.previous_version(version["id"])
            chosen = {**version, "diff": colored(diff(previous["content"] if previous else "", version["content"],
                                                      f"#{previous['id']}" if previous else "–", f"#{version['id']}"))}
    current = st.config()[3]
    return render(
        request, "history.html", status_code=400 if errors else 200, versions=versions, chosen=chosen,
        current=current, audit=st.db.audit(100), errors=errors, notice=notice,
    )


@router.get("/historia", response_class=HTMLResponse)
async def history(request: Request, user: dict = Depends(require_user)):
    t = translator(lang(request))
    restored = number(request.query_params.get("przywrocono"))
    return history_page(request, notice=t("restored", id=restored) if restored is not None else None)


@router.post("/historia/przywroc")
async def history_restore(request: Request, user: dict = Depends(require_user)):
    form = await checked_form(request, user)
    st = panel(request)
    t = translator(lang(request))
    wanted = number(form.get("id"))
    if wanted is None:
        return RedirectResponse("/historia", status_code=303)
    if not reauth_ok(request, user, str(form.get("password", "")), "historia"):
        return history_page(request, errors=[t("wrong_password")])
    try:
        st.restore_version(wanted, login=user["login"], ip=client_ip(request))
    except SaveError as exc:
        return history_page(request, errors=[str(exc)])
    return RedirectResponse(f"/historia?przywrocono={wanted}", status_code=303)
