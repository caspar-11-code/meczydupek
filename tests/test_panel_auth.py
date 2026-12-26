"""Panel administratora: logowanie, blokada, sesje, CSRF, nagłówki, konta z konsoli, Przegląd tylko do odczytu."""

from datetime import datetime

import pytest

from app.bridge import STATUS_KEY
from app.content_filter import is_forbidden
from app.panel import auth, konto
from app.panel.common import NAV_LINKS as NAV
from app.panel.common import safe_next
from app.panel.i18n import EN, PL

from panel_helpers import PASSWORD, csrf_of, login, logged_in, make_client, page_csrf


def test_pages_require_login(tmp_path):
    client, _, _ = make_client(tmp_path)
    for path, _ in NAV:
        response = client.get(path)
        assert response.status_code == 303 and response.headers["location"].startswith("/logowanie")
    assert client.get("/prosba/1").status_code == 401
    assert client.get("/zdrowie").text == "ok"


def test_login_and_logout(tmp_path):
    client, _, settings = make_client(tmp_path)
    bad = login(client, password="zle-haslo-zle-haslo")
    assert bad.status_code == 401 and "Nieprawidłowy login lub hasło." in bad.text
    unknown = login(client, user="nikt")
    assert unknown.status_code == 401
    ok = login(client)
    assert ok.status_code == 303 and ok.headers["location"] == "/"
    cookie = ok.headers["set-cookie"].lower()
    assert "mdk_sesja=" in cookie and "httponly" in cookie and "samesite=strict" in cookie
    overview = client.get("/")
    assert overview.status_code == 200 and "Przegląd" in overview.text and "admin" in overview.text
    assert client.post("/wyloguj", data={"csrf": "zly"}).status_code == 403
    out = client.post("/wyloguj", data={"csrf": csrf_of(overview.text)})
    assert out.status_code == 303 and out.headers["location"] == "/logowanie?wylogowano=1"
    assert client.get("/").status_code == 303
    actions = [entry["action"] for entry in client.app.state.panel.db.audit()]
    assert actions[:4] == ["logout", "login_ok", "login_fail", "login_fail"]


def test_lockout_after_failed_attempts(tmp_path):
    client, clock, _ = make_client(tmp_path)
    for _ in range(auth.MAX_FAILURES - 1):
        assert login(client, password="niepoprawne-haslo").status_code == 401
    blocked = login(client, password="niepoprawne-haslo")
    assert blocked.status_code == 429 and "Za dużo nieudanych prób" in blocked.text
    assert login(client).status_code == 429  # nawet dobre hasło w czasie blokady
    db = client.app.state.panel.db
    assert any(e["action"] == "lockout" for e in db.audit())
    clock.advance(minutes=16)
    assert login(client).status_code == 303  # blokada mija po 15 min
    # odblokowanie z konsoli
    client.cookies.clear()
    for _ in range(auth.MAX_FAILURES):
        login(client, password="niepoprawne-haslo")
    assert login(client).status_code == 429
    assert konto.main(["odblokuj", "admin"], db=db) == 0
    client.cookies.clear()
    assert login(client).status_code == 303


def test_csrf_required(tmp_path):
    client, _, _ = make_client(tmp_path)
    client.get("/logowanie")
    no_token = client.post("/logowanie", data={"login": "admin", "password": PASSWORD, "csrf": "cudzy"})
    assert no_token.status_code == 403
    assert login(client).status_code == 303
    assert client.post("/prosba", data={"kind": "sync", "csrf": "cudzy"}).status_code == 403
    assert client.app.state.panel.requests() == []


@pytest.mark.parametrize("value", ["zażółć", "\U0001F600", "a" * 5000])
def test_strange_csrf_is_refused_not_an_error(tmp_path, value):
    """Znaki spoza ASCII w znaczniku formularza: zwykła odmowa, a nie błąd serwera."""
    client, _, _ = make_client(tmp_path)
    client.get("/logowanie")
    assert client.post("/logowanie", data={"login": "admin", "password": PASSWORD, "csrf": value}).status_code == 403
    login(client)
    assert client.post("/prosba", data={"kind": "sync", "csrf": value}).status_code == 403


def test_security_headers_and_host(tmp_path):
    client, _, _ = logged_in(tmp_path)
    page = client.get("/")
    csp = page.headers["content-security-policy"]
    assert "default-src 'self'" in csp and "frame-ancestors 'none'" in csp and "script-src 'self'" in csp
    assert page.headers["x-frame-options"] == "DENY" and page.headers["cache-control"] == "no-store"
    assert "<script>" not in page.text and "http://" not in page.text.replace("http://localhost", "")
    assert client.get("/static/panel.css").headers.get("cache-control") != "no-store"
    assert client.get("/", headers={"host": "zla-strona.example"}).status_code == 400  # DNS rebinding


def test_idle_session_expires(tmp_path):
    client, clock, settings = logged_in(tmp_path)
    clock.advance(minutes=29)
    assert client.get("/").status_code == 200
    clock.advance(minutes=31)
    response = client.get("/")
    assert response.status_code == 303 and response.headers["location"] == "/logowanie?wygasla=1"


def test_overview_shows_bot_status(tmp_path):
    client, clock, _ = logged_in(tmp_path)
    store = client.app.state.panel.bot_store
    status = {
        "version": "0.3.0", "updated": "2026-12-01T09:59:40+01:00", "mode": "live", "mode_source": "baza",
        "last_sync": "2026-12-01T09:50:00+01:00", "items": 182, "errors": ["01/12 09:00 kanał: 403"],
        "secrets": {"jira": True, "discord": True}, "ai": {"enabled": True, "loaded": False, "fragments": 950},
        "config": {"error": None, "restart_pending": ["jira.site"]},
    }
    store.set_json(STATUS_KEY, status)
    page = client.get("/").text
    assert "01/12/2026 09:50" in page and "182 elementów" in page and "kanał: 403" in page
    assert "Czekają na restart bota: jira.site." in page and "model zwolniony z pamięci" in page
    assert "Bot nie odpowiada" not in page
    assert "Codzienne przypominajki (DM)" in page  # najbliższe wysyłki z config
    clock.advance(minutes=10)
    assert "Bot nie odpowiada" in client.get("/").text


def test_recent_requests_without_discord_markup(tmp_path):
    client, _, _ = logged_in(tmp_path)
    client.post("/prosba", data={"kind": "preview", "csrf": page_csrf(client), "next": "/"})
    store = client.app.state.panel.bot_store
    store.claim_panel_request(datetime(2026, 12, 1, 10, 0))
    text = "**01/12/2026 → kanał** [R1-01](<https://test.atlassian.net/browse/PROJ-1>) Pierwsze"
    store.finish_panel_request(1, "done", {"text": text}, datetime(2026, 12, 1, 10, 0, 5))
    page = client.get("/").text
    assert "01/12/2026 → kanał R1-01 Pierwsze" in page and "**" not in page


def test_buttons_queue_requests(tmp_path):
    client, _, _ = logged_in(tmp_path)
    token = page_csrf(client)
    response = client.post("/prosba", data={"kind": "sync", "csrf": token, "next": "/"})
    assert response.status_code == 303 and response.headers["location"] == "/?prosba=1"
    [request] = client.app.state.panel.requests()
    assert (request["kind"], request["who"], request["status"]) == ("sync", "admin", "pending")
    page = client.get("/?prosba=1").text
    assert 'data-poll="1"' in page
    assert client.get("/prosba/1").json() == {"status": "pending", "done": False}
    # Zmiana trybu nie idzie zwykłym przyciskiem (wymaga hasła na ekranie Tryb).
    client.post("/prosba", data={"kind": "mode", "csrf": token, "next": "//inna.strona"})
    assert len(client.app.state.panel.requests()) == 1


def test_accounts_from_console(tmp_path, capsys):
    client, _, _ = logged_in(tmp_path)
    db = client.app.state.panel.db
    assert konto.main(["dodaj", "druga"], db=db, password="krotkie") == 1
    assert konto.main(["dodaj", "Zły Login!"], db=db, password=PASSWORD) == 1
    assert konto.main(["dodaj", "druga"], db=db, password=PASSWORD + "2") == 0
    assert konto.main(["lista"], db=db) == 0
    assert "admin" in capsys.readouterr().out
    assert db.admin_hash("druga").startswith("$argon2id$")
    assert konto.main(["haslo", "admin"], db=db, password=PASSWORD + "x") == 0
    assert client.get("/").status_code == 303  # zmiana hasła wylogowuje
    assert konto.main(["usun", "druga"], db=db) == 0 and db.admin_hash("druga") is None


def test_language_switch(tmp_path):
    client, _, _ = logged_in(tmp_path)
    switch = client.get("/jezyk/en?next=/harmonogram")
    assert switch.headers["location"] == "/harmonogram"
    assert "Overview" in client.get("/").text and "Sign out" in client.get("/").text
    assert client.get("/jezyk/pl?next=//zla.strona").headers["location"] == "/"


def test_redirects_stay_in_the_panel():
    for own in ("/", "/zadania?osoba=Michał&status=w toku#lista", "/podglad?dni=7"):
        assert safe_next(own) == own
    # przeglądarka pomija tabulatory i końce wierszy w adresie, a „\\” czyta jak „/”
    for foreign in (None, "", "zla.strona", "https://zla.strona", "//zla.strona", "///zla.strona", "/\\zla.strona", "\\\\zla.strona",
                    "/\t/zla.strona", "/\n/zla.strona", "/\r/zla.strona", "javascript:alert(1)", " //zla.strona"):
        assert safe_next(foreign) == "/", foreign


def test_every_screen_renders_in_both_languages(tmp_path):
    client, _, _ = logged_in(tmp_path)
    for code in ("pl", "en"):
        client.get(f"/jezyk/{code}")
        for path, key in NAV:
            page = client.get(path)
            assert page.status_code == 200, path
            assert (PL if code == "pl" else EN)[key] in page.text
            if path != "/ai":  # ekran AI pokazuje z założenia listę słów, po których bot pomija pliki
                assert not is_forbidden(page.text), path


def test_texts_follow_content_rules():
    assert set(PL) == set(EN)
    assert [key for key, text in PL.items() if is_forbidden(text)] == []
    assert [key for key, text in EN.items() if is_forbidden(text)] == []
