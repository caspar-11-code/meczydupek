"""Wspólne dla stron panelu: szablony, język, sesja, CSRF, paski ostrzeżeń."""

from __future__ import annotations

import re
from datetime import date, datetime
from pathlib import Path
from typing import Any

from fastapi import Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from markupsafe import Markup, escape
from starlette.datastructures import FormData

from .. import __version__
from ..config import ICONS
from . import auth
from .i18n import LANGS, translator
from .icons import icon, logo
from .state import PanelState

SESSION_COOKIE = "mdk_sesja"
LOGIN_CSRF_COOKIE = "mdk_logowanie"
LANG_COOKIE = "mdk_jezyk"

# Menu boczne: grupa → (adres, klucz tekstu, ikona z _icons.html).
NAV = [
    ("nav_group_bot", [
        ("/", "nav_overview", "dashboard"), ("/zadania", "nav_tasks", "tasks"), ("/podglad", "nav_preview", "eye"),
        ("/tryb", "nav_mode", "toggle"),
    ]),
    ("nav_group_settings", [
        ("/harmonogram", "nav_schedule", "calendar"), ("/przypomnienia", "nav_reminders", "bell"),
        ("/osoby", "nav_people", "people"), ("/ai", "nav_ai", "spark"), ("/baza-wiedzy", "nav_knowledge", "book"),
        ("/wyglad", "nav_look", "palette"),
    ]),
    ("nav_group_system", [
        ("/jira", "nav_jira", "link"), ("/historia", "nav_history", "history"),
    ]),
]


NAV_LINKS = [(href, key) for _, links in NAV for href, key, _ in links]


def nav_active(path: str, href: str) -> bool:
    return path == href or (href != "/" and path.startswith(href + "/"))

templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))


def fmt_dt(value: Any) -> str:
    if not value:
        return "–"
    when = datetime.fromisoformat(value) if isinstance(value, str) else value
    return f"{when:%d/%m/%Y %H:%M}"


def fmt_d(value: Any) -> str:
    if not value:
        return "–"
    day = date.fromisoformat(value) if isinstance(value, str) else value
    return f"{day:%d/%m/%Y}"


def fmt_size(value: int, language: str) -> str:
    """Rozmiar pliku jak w Eksploratorze Windows (tak samo liczy panel.js przy wybranych plikach)."""
    if value < 1024:
        return f"{value} B"
    if value < 1024 * 1024:
        return f"{round(value / 1024)} KB"
    text = f"{value / 1024 / 1024:.1f} MB"
    return text.replace(".", ",") if language == "pl" else text


templates.env.filters["dt"] = fmt_dt
templates.env.filters["d"] = fmt_d
templates.env.filters["size"] = fmt_size

_MD_LINK = re.compile(r"\[([^\]]+)\]\(<?[^)>]+>?\)")


def plain(text: str) -> str:
    """Odpowiedź bota w formacie Discorda (linki [ID](<url>), **pogrubienia**) jako zwykły tekst w panelu."""
    return _MD_LINK.sub(r"\1", str(text or "")).replace("**", "")


templates.env.filters["plain"] = plain

_MD_BOLD = re.compile(r"\*\*(.+?)\*\*", re.S)
_MD_LINK_HTML = re.compile(r"\[([^\]]+)\]\((?:&lt;)?(https?://[^\s)]+?)(?:&gt;)?\)")


def discord_html(text: str) -> Markup:
    """Wiadomość bota (format Discorda) w Podglądzie: pogrubienia i linki do Jiry jak na Discordzie, reszta jako tekst."""
    safe = str(escape(str(text or "")))
    safe = _MD_LINK_HTML.sub(r'<a href="\2" target="_blank" rel="noopener noreferrer">\1</a>', safe)
    return Markup(_MD_BOLD.sub(r"<strong>\1</strong>", safe))


templates.env.filters["discord"] = discord_html


# Opisy zmian config zapisane w historii po polsku (stare wpisy też) – na ekranie w języku panelu.
NOTE_KEYS = {
    "harmonogram": "note_schedule", "przypomnienia": "note_reminders", "osoby i liderzy": "note_people", "AI": "note_ai",
    "Jira": "note_jira", "język bota": "note_language", "ikona": "note_icon", "plan trybu live": "note_live_plan",
    "stan zastany (przed zmianą z panelu)": "note_initial",
}


def note_label(note: str | None, t) -> str:
    if not note:
        return ""
    restored = re.fullmatch(r"przywrócenie wersji #(\d+)", note)
    if restored:
        return t("note_restore", id=restored.group(1))
    return t(NOTE_KEYS[note]) if note in NOTE_KEYS else note


templates.env.globals["note_label"] = note_label
templates.env.globals["nav_active"] = nav_active
templates.env.globals["icon"] = icon
templates.env.globals["logo"] = logo


class LoginRequired(Exception):
    pass


class CsrfFailed(Exception):
    pass


def panel(request: Request) -> PanelState:
    return request.app.state.panel


def safe_next(value: str | None) -> str:
    """Tylko ścieżki w panelu – bez przekierowań na inne strony."""
    if value and value.startswith("/") and not value.startswith("//") and "\\" not in value and value.isprintable():
        return value
    return "/"


def number(raw: Any) -> int | None:
    """Numer z adresu albo formularza; wszystko inne (także zbyt długie) → None zamiast błędu serwera."""
    text = str(raw or "").strip()
    return int(text) if text.isascii() and text.isdigit() and len(text) <= 15 else None


def client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def lang(request: Request) -> str:
    value = request.cookies.get(LANG_COOKIE, "pl")
    return value if value in LANGS else "pl"


def current_user(request: Request) -> dict | None:
    if not hasattr(request.state, "user"):
        st = panel(request)
        request.state.user = auth.get_session(
            st.db, request.cookies.get(SESSION_COOKIE), st.now(), st.settings.idle
        )
    return request.state.user


def require_user(request: Request) -> dict:
    user = current_user(request)
    if user is None:
        raise LoginRequired()
    return user


async def checked_form(request: Request, user: dict) -> FormData:
    """Formularz z poprawnym tokenem CSRF tej sesji – inaczej CsrfFailed."""
    form = await request.form()
    if not auth.same(form.get("csrf"), user["csrf"]):
        raise CsrfFailed()
    return form


def banners(st: PanelState, t, status: dict | None) -> list[tuple[str, str]]:
    result = []
    if not status:
        result.append(("warn", t("bot_never")))
    elif not st.bot_alive(status):
        result.append(("warn", t("bot_offline", when=fmt_dt(status.get("updated")))))
    cfg, error, _, _ = st.config()
    if error:
        result.append(("error", f"{t('config_invalid')} {error}"))
    if status:
        config = status.get("config") or {}
        if config.get("error") and not error:
            result.append(("error", f"{t('bot_config_error')} {config['error']}"))
        if config.get("restart_pending"):
            result.append(("info", t("restart_pending", keys=", ".join(config["restart_pending"]))))
    return result


def render(request: Request, template: str, *, status_code: int = 200, **context: Any) -> HTMLResponse:
    st = panel(request)
    language = lang(request)
    cfg = st.config()[0]
    bot_lang = cfg.language if cfg else "pl"
    t = translator(language, bot_lang)
    user = current_user(request)
    status = st.bot_status() if user else None
    base = {
        "request": request,
        "t": t,
        "lang": language,
        "user": user,
        "csrf": user["csrf"] if user else "",
        "nav": NAV,
        # strona pokazana po wysłaniu formularza ma jego adres, a tego nie da się otworzyć: liczy się adres ekranu
        "path": request.url.path if request.method == "GET" else "/" + request.url.path.split("/")[1],
        "version": __version__,
        "banners": banners(st, t, status) if user else [],
        "bot_mode": (status or {}).get("mode"),
        "bot_lang": bot_lang,
        "mark": cfg.icon if cfg else ICONS[0],
        "bot_alive": st.bot_alive(status) if user else None,
        "demo": st.settings.demo,
    }
    return templates.TemplateResponse(request, template, base | context, status_code=status_code)
