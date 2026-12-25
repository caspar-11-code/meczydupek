"""Ekran „Baza wiedzy”: pliki z katalogu dokumentów i ich stan w indeksie, wgrywanie, usuwanie, przebudowa.

Panel zapisuje i usuwa pliki sam. Indeks należy do bota: przebudowuje go na prośbę `reindex`, a o usuniętym pliku
zapomina od razu na prośbę `forget`. Wgrany plik trafia do odpowiedzi AI dopiero po zatwierdzeniu.
"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from starlette.datastructures import UploadFile
from starlette.exceptions import HTTPException

from ..ai.documents import SUPPORTED
from . import docfiles
from .common import checked_form, client_ip, lang, number, panel, render, require_user
from .docfiles import MB, Refused
from .i18n import translator
from .web_helpers import request_box

router = APIRouter()

MAX_REQUEST = 2 * docfiles.MAX_TOTAL  # powyżej serwer przerywa odbiór (413); do tej wielkości panel odpowiada z wyjaśnieniem
LIMITS = {
    "types": sorted(SUPPORTED), "file": docfiles.MAX_FILE, "file_mb": docfiles.MAX_FILE // MB,
    "total": docfiles.MAX_TOTAL, "total_mb": docfiles.MAX_TOTAL // MB, "count": docfiles.MAX_FILES,
}


def next_step(result: dict, docs: dict | None) -> str | None:
    """Co zrobić z plikami z tego wgrania. Według ich stanu teraz: strona z wynikiem bywa otwierana ponownie."""
    states = {f["name"]: f["state"] for f in docs["files"]} if docs else {}
    now = {states.get(name) for name in result["saved"] + result["replaced"]}
    if "new" in now:
        return "new"
    if now & {"changed", "waiting"}:
        return "again"
    return "done" if "indexed" in now else None


def knowledge_page(request: Request, *, errors: list | None = None, errors_title: str | None = None, status_code: int = 200):
    st = panel(request)
    t = translator(lang(request))
    cfg = st.config()[0]
    status = st.bot_status() or {}
    box = request_box(st, request)
    if box is None:  # bez numeru w adresie: tylko prośba, na którą warto jeszcze spojrzeć
        box = next((r for r in st.requests(1, "reindex") if r["status"] != "done"), None)
    entry = st.db.audit_entry(number(request.query_params.get("wynik")) or 0)
    result = entry["details"] if entry and entry["action"] == "docs_upload" else None
    docs = st.documents(cfg) if cfg else None
    if result:
        result["next"] = next_step(result, docs)
        result["refused"] = [(r["name"], t(r["why"], **r["values"])) for r in result["refused"]]
    return render(
        request, "knowledge.html", status_code=status_code, cfg=cfg, docs=docs,
        ai_enabled=bool((status.get("ai") or {}).get("enabled")) or bool(cfg and cfg.ai.enabled),
        box=box, result=result, limits=LIMITS, errors=errors, errors_title=errors_title,
        notice=t("doc_deleted") if request.query_params.get("ok") == "deleted" else None,
    )


@router.get("/baza-wiedzy", response_class=HTMLResponse)
async def knowledge(request: Request, user: dict = Depends(require_user)):
    return knowledge_page(request)


@router.post("/baza-wiedzy/wgraj", max_body_size=MAX_REQUEST)
async def upload(request: Request, user: dict = Depends(require_user)):
    st = panel(request)
    t = translator(lang(request))
    try:
        await request.form(max_files=5 * docfiles.MAX_FILES, max_fields=10)
    except HTTPException:
        return knowledge_page(request, errors=[t("up_unreadable")], status_code=400)
    try:
        form = await checked_form(request, user)
        cfg = st.config()[0]
        files = [f for f in form.getlist("files") if isinstance(f, UploadFile) and f.filename]
        problem = None
        if not files:
            problem = t("up_none")
        elif len(files) > docfiles.MAX_FILES or sum(f.size or 0 for f in files) > docfiles.MAX_TOTAL:
            problem = t("up_too_much", count=docfiles.MAX_FILES, total=LIMITS["total_mb"])
        elif cfg is None or not docfiles.writable(st.docs_root(cfg)):
            problem = t("docs_read_only")
        if problem:
            return knowledge_page(request, errors=[problem], status_code=400)

        saved, replaced, refused, seen = [], [], [], set()
        for item in files:
            try:
                wanted = docfiles.clean_name(item.filename).casefold()
                if wanted in seen:
                    raise Refused("doc_twice")
                seen.add(wanted)
                name, again = await asyncio.to_thread(
                    docfiles.save, st.docs_root(cfg), item.filename, item.file, cfg.ai.exclude_name_patterns,
                    replace=form.get("replace") == "1",
                )
                (replaced if again else saved).append(name)
            except Refused as exc:
                refused.append({"name": docfiles.last_part(item.filename)[:200], "why": exc.key, "values": exc.values})
    finally:
        await request.close()  # pliki tymczasowe zajmują pamięć kontenera
    entry = st.db.log(st.now(), user["login"], client_ip(request), "docs_upload",
                      {"saved": saved, "replaced": replaced, "refused": refused})
    return RedirectResponse(f"/baza-wiedzy?wynik={entry}", status_code=303)


@router.post("/baza-wiedzy/usun")
async def delete(request: Request, user: dict = Depends(require_user)):
    form = await checked_form(request, user)
    st = panel(request)
    t = translator(lang(request))
    cfg = st.config()[0]
    name = str(form.get("name", ""))
    if cfg is None or name not in [f["name"] for f in st.documents(cfg)["files"]]:
        return knowledge_page(request, errors=[t("doc_missing")], errors_title=t("doc_not_deleted"), status_code=404)
    if form.get("confirmed") != "1":  # bez JavaScriptu nie ma okna potwierdzenia, więc pyta osobna strona
        return render(request, "knowledge_delete.html", name=name)
    try:
        await asyncio.to_thread(docfiles.delete, st.docs_root(cfg), name, cfg.ai.exclude_name_patterns)
    except Refused as exc:
        return knowledge_page(request, errors=[t(exc.key, **exc.values)], errors_title=t("doc_not_deleted"), status_code=400)
    st.db.log(st.now(), user["login"], client_ip(request), "docs_delete", {"deleted": [name]})
    request_id = st.ask_bot("forget", {"names": [name]}, login=user["login"], ip=client_ip(request))
    return RedirectResponse(f"/baza-wiedzy?ok=deleted&prosba={request_id}", status_code=303)
