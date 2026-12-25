"""Pomocnicze dane do szablonów: token Jiry, wynik prośby do bota."""

from __future__ import annotations

from datetime import datetime

from fastapi import Request

from ..config import Config
from .common import number
from .state import PanelState


def token_info(cfg: Config | None, now: datetime) -> dict | None:
    if cfg is None or cfg.jira.token_expires is None:
        return None
    left = (cfg.jira.token_expires - now.date()).days
    return {"date": cfg.jira.token_expires, "days": left, "expired": left < 0, "soon": 0 <= left <= 30}


def request_box(st: PanelState, request: Request, kind: str | None = None) -> dict | None:
    """Prośba z adresu (?prosba=N) albo ostatni wynik danego rodzaju – do pokazania na ekranie."""
    wanted = number(request.query_params.get("prosba"))
    if wanted is not None:
        found = st.request(wanted)
        if found and (kind is None or found["kind"] == kind):
            return found
    return st.last_result(kind) if kind else None


def sync_state(cfg: Config | None, status: dict, now: datetime) -> str:
    """Odczyt Jiry: ok, gdy świeży (do 3 cykli odczytu, min. 30 min); błąd, gdy w ostatnich błędach jest Jira."""
    errors = " ".join(status.get("errors") or []).lower()
    if "jira" in errors:
        return "error"
    last = status.get("last_sync")
    if not last or cfg is None:
        return "warn"
    when = datetime.fromisoformat(last)
    if when.tzinfo is None:
        when = when.replace(tzinfo=now.tzinfo)
    limit = max(3 * cfg.jira.poll_minutes, 30) * 60
    return "ok" if (now - when).total_seconds() <= limit else "warn"


def relative_day(when: datetime | None, now: datetime) -> tuple[str, dict]:
    """Klucz tekstu i wartości: dziś / jutro / za N dni."""
    if when is None:
        return "", {}
    days = (when.date() - now.date()).days
    if days <= 0:
        return "rel_today", {}
    if days == 1:
        return "rel_tomorrow", {}
    return "rel_days", {"days": days}
