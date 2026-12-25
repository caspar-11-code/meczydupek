"""Ekran „Wygląd”: ikona bota w panelu (config.yaml → `icon`) i, na życzenie, ten sam obraz jako awatar na Discordzie.

Awatar zmienia bot (prośba `avatar`), bo tylko on ma połączenie z Discordem. Obrazy są w plikach panelu.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from ..config import ICONS
from .common import checked_form, client_ip, lang, panel, render, require_user
from .forms import notice_of, save_and_redirect
from .i18n import translator
from .web_helpers import request_box

router = APIRouter()


def look_page(request: Request, chosen: str | None, *, errors: list | None = None, discord: bool = False):
    st = panel(request)
    t = translator(lang(request))
    notice = None if errors else (t("look_saved") if request.query_params.get("ok") == "saved" else notice_of(request, t))
    return render(
        request, "appearance.html", status_code=400 if errors else 200, chosen=chosen, marks=ICONS, discord=discord,
        digest=st.config()[3], errors=errors, notice=notice, box=request_box(st, request),
    )


@router.get("/wyglad", response_class=HTMLResponse)
async def look(request: Request, user: dict = Depends(require_user)):
    cfg = panel(request).config()[0]
    return look_page(request, cfg.icon if cfg else None)


@router.post("/wyglad")
async def look_save(request: Request, user: dict = Depends(require_user)):
    form = await checked_form(request, user)
    wanted = str(form.get("icon", ""))
    on_discord = form.get("discord") == "1"
    if wanted not in ICONS:
        return RedirectResponse("/wyglad", status_code=303)
    saved = save_and_redirect(
        request, user, form, [(("icon",), wanted)], "ikona", "/wyglad",
        lambda messages: look_page(request, wanted, errors=messages, discord=on_discord),
    )
    if not on_discord or saved.status_code != 303:
        return saved
    number = panel(request).ask_bot("avatar", {"icon": wanted}, login=user["login"], ip=client_ip(request))
    changed = "ok=saved" in saved.headers["location"]
    return RedirectResponse(f"/wyglad?{'ok=saved&' if changed else ''}prosba={number}", status_code=303)
