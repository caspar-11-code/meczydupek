"""Aplikacja panelu: nagłówki bezpieczeństwa, logowanie i wylogowanie, język, prośby do bota, zdrowie."""

from __future__ import annotations

import secrets
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import auth
from .common import (
    LANG_COOKIE, LOGIN_CSRF_COOKIE, SESSION_COOKIE, CsrfFailed, LoginRequired, checked_form, client_ip, current_user,
    lang, number, panel, render, require_user, safe_next,
)
from .i18n import LANGS, translator
from .settings import PanelSettings
from .state import PanelState

CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; form-action 'self'; "
    "frame-ancestors 'none'; base-uri 'none'; object-src 'none'"
)
SECURITY_HEADERS = {
    "Content-Security-Policy": CSP,
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
}
MAX_BODY = 1_000_000  # bajtów; największy formularz panelu ma kilkanaście kB, większe żądanie → 413 (wgrywanie plików: knowledge.py)


def create_app(settings: PanelSettings | None = None) -> FastAPI:
    settings = settings or PanelSettings.from_env()
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, max_body_size=MAX_BODY)
    app.state.panel = PanelState(settings)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(settings.allowed_hosts))

    @app.middleware("http")
    async def headers(request: Request, call_next):
        response = await call_next(request)
        for name, value in SECURITY_HEADERS.items():
            response.headers.setdefault(name, value)
        if not request.url.path.startswith("/static/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    app.mount("/static", StaticFiles(directory=str(Path(__file__).parent / "static")), name="static")

    @app.exception_handler(LoginRequired)
    async def login_required(request: Request, exc: LoginRequired):
        if request.url.path.startswith("/prosba/"):
            return JSONResponse({"error": "login"}, status_code=401)
        expired = "?wygasla=1" if request.cookies.get(SESSION_COOKIE) else ""
        response = RedirectResponse(f"/logowanie{expired}", status_code=303)
        response.delete_cookie(SESSION_COOKIE, path="/")
        return response

    @app.exception_handler(CsrfFailed)
    async def csrf_failed(request: Request, exc: CsrfFailed):
        return render(request, "message.html", status_code=403, level="error", key="csrf_error")

    def set_cookie(response: Response, name: str, value: str, *, path: str = "/", max_age: int | None = None) -> None:
        response.set_cookie(
            name, value, path=path, max_age=max_age, httponly=True, samesite="strict", secure=settings.secure_cookie
        )

    # --- logowanie ---------------------------------------------------------------------

    def login_page(request: Request, *, message: str | None = None, level: str = "error", status_code: int = 200,
                   login_value: str = ""):
        st = panel(request)
        token = secrets.token_urlsafe(24)
        # Przed zalogowaniem tylko kropka „bot działa / nie odpowiada” – bez danych projektu.
        bot_state = "alive" if st.bot_alive(st.bot_status()) else "dead"
        response = render(
            request, "login.html", status_code=status_code, message=message, level=level, login_csrf=token,
            no_accounts=not st.db.admins(), demo_hint=st.settings.demo_hint, bot_state=bot_state,
            login_value=login_value[:32], remote=st.settings.remote,
        )
        set_cookie(response, LOGIN_CSRF_COOKIE, token, path="/logowanie")
        return response

    @app.get("/logowanie", response_class=HTMLResponse)
    async def login_form(request: Request):
        if current_user(request):
            return RedirectResponse("/", status_code=303)
        t = translator(lang(request))
        if request.query_params.get("wygasla"):
            return login_page(request, message=t("session_expired"), level="info")
        if request.query_params.get("wylogowano"):
            return login_page(request, message=t("logged_out"), level="info")
        return login_page(request)

    @app.post("/logowanie")
    async def login(request: Request):
        st = panel(request)
        t = translator(lang(request))
        form = await request.form()
        if not auth.same(form.get("csrf"), request.cookies.get(LOGIN_CSRF_COOKIE)):
            raise CsrfFailed()
        ip = client_ip(request)
        now = st.now()
        login_name = str(form.get("login", "")).strip().lower()[:64]
        password = str(form.get("password", ""))[:1024]
        minutes = auth.locked_minutes(st.db, login_name, ip, now)
        if minutes:
            return login_page(request, message=t("locked", minutes=minutes), status_code=429)
        if not auth.verify_password(st.db, login_name, password):
            auth.record_attempt(st.db, login_name, ip, False, now)
            st.db.log(now, login_name, ip, "login_fail")
            minutes = auth.locked_minutes(st.db, login_name, ip, now)
            if minutes:
                st.db.log(now, login_name, ip, "lockout", {"minutes": minutes})
                return login_page(request, message=t("locked", minutes=minutes), status_code=429)
            return login_page(request, message=t("login_failed"), status_code=401, login_value=login_name)
        auth.record_attempt(st.db, login_name, ip, True, now)
        auth.purge_sessions(st.db, now)
        token = auth.create_session(st.db, login_name, ip, now)
        st.db.log(now, login_name, ip, "login_ok")
        response = RedirectResponse("/", status_code=303)
        set_cookie(response, SESSION_COOKIE, token)
        response.delete_cookie(LOGIN_CSRF_COOKIE, path="/logowanie")
        return response

    @app.post("/wyloguj")
    async def logout(request: Request, user: dict = Depends(require_user)):
        await checked_form(request, user)
        st = panel(request)
        auth.delete_session(st.db, request.cookies.get(SESSION_COOKIE))
        st.db.log(st.now(), user["login"], client_ip(request), "logout")
        response = RedirectResponse("/logowanie?wylogowano=1", status_code=303)
        response.delete_cookie(SESSION_COOKIE, path="/")
        return response

    @app.get("/jezyk/{code}")
    async def language(code: str, request: Request):
        response = RedirectResponse(safe_next(request.query_params.get("next")), status_code=303)
        if code in LANGS:
            set_cookie(response, LANG_COOKIE, code, max_age=365 * 24 * 3600)
        return response

    @app.get("/zdrowie", response_class=PlainTextResponse)
    async def health():
        return "ok"

    # --- prośby do bota (stan dla odświeżania strony) -----------------------------------------

    @app.get("/prosba/{request_id}")
    async def request_status(request_id: str, request: Request, user: dict = Depends(require_user)):
        wanted = number(request_id)
        found = panel(request).request(wanted) if wanted is not None else None
        if found is None:
            return JSONResponse({"error": "brak"}, status_code=404)
        return {"status": found["status"], "done": found["status"] in ("done", "error")}

    from . import forms, knowledge, look, tasks, views

    app.include_router(views.router)
    app.include_router(forms.router)
    app.include_router(tasks.router)
    app.include_router(look.router)
    app.include_router(knowledge.router)
    return app
