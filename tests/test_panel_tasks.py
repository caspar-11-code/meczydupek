"""Panel 0.5.0: ekran Zadania (przegląd, akceptacja, szybkie akcje przez kolejkę próśb), tryb demo na logowaniu."""

import re
from dataclasses import replace
from datetime import date

from app.model import Item
from app.panel.settings import PanelSettings
from app.store import Store

from panel_helpers import PASSWORD, login, logged_in, make_client, page_csrf

ACCEPT_KEY = "PROJ-900"


def bot_items(items) -> dict:
    """Plan z testów + zadanie po terminie (R2-01) i propozycja z /dodaj czekająca na akceptację (bez terminu)."""
    data = dict(items)
    r201 = next(k for k, i in data.items() if i.plan_id == "R2-01")
    data[r201] = replace(data[r201], due=date(2026, 11, 20))
    data[ACCEPT_KEY] = Item(
        key=ACCEPT_KEY, summary="Sprawdzić nowe karty w testach", kind="task", status_id="10004", status="todo",
        labels=["do-akceptacji"], description="Dodane przez Discord: Tomek. Czeka na akceptację.",
    )
    return data


def with_items(settings, items) -> None:
    store = Store(settings.bot_db)
    store.save_items("last", bot_items(items))
    store.set("last_sync", "2026-12-01T09:50:00+01:00")
    store.close()


def requests(settings) -> list[dict]:
    store = Store(settings.bot_db)
    try:
        return store.panel_requests(50)
    finally:
        store.close()


# --- tryb demo ----------------------------------------------------------------------------------


def test_demo_hint_only_in_demo_mode(tmp_path, monkeypatch):
    secret = "haslo-demo-tylko-do-pokazu"
    (tmp_path / "prod").mkdir()
    (tmp_path / "demo").mkdir()
    prod, _, _ = make_client(tmp_path / "prod", demo_login="admin", demo_password=secret)
    page = prod.get("/logowanie").text
    assert "data-demo-hint" not in page and secret not in page
    assert login(prod).status_code == 303 and "badge demo" not in prod.get("/").text

    demo, _, _ = make_client(tmp_path / "demo", demo=True, demo_login="admin", demo_password=secret)
    page = demo.get("/logowanie").text
    assert "data-demo-hint" in page and secret in page
    assert login(demo).status_code == 303 and "badge demo" in demo.get("/").text

    # flaga bez danych albo dane bez flagi – nic się nie pokazuje
    assert PanelSettings(config_file=tmp_path / "c.yaml", data=tmp_path, demo=True).demo_hint is None
    monkeypatch.delenv("MDK_PANEL_DEMO", raising=False)
    monkeypatch.setenv("MDK_PANEL_DEMO_LOGIN", "admin")
    monkeypatch.setenv("MDK_PANEL_DEMO_PASSWORD", secret)
    assert PanelSettings.from_env().demo_hint is None
    monkeypatch.setenv("MDK_PANEL_DEMO", "1")
    assert PanelSettings.from_env().demo_hint == ("admin", secret)


def test_login_page_states_and_helpers(tmp_path):
    client, _, _ = make_client(tmp_path)
    page = client.get("/logowanie").text
    assert 'data-pw-toggle' in page and 'data-caps="caps"' in page and "bot nie odpowiada" in page
    assert '<script src="/static/theme.js' in page and 'href="/static/ikona-clock.svg' in page
    failed = login(client, password="zle-haslo-zle-haslo")
    assert failed.status_code == 401 and 'value="admin"' in failed.text and "zle-haslo" not in failed.text
    assert "Wylogowano." in client.get("/logowanie?wylogowano=1").text
    assert "Sesja wygasła" in client.get("/logowanie?wygasla=1").text
    for _ in range(4):
        login(client, password="zle-haslo-zle-haslo")
    locked = login(client, password=PASSWORD)
    assert locked.status_code == 429 and re.search(r"Spróbuj ponownie za \d+ min\.", locked.text)
    assert client.get("/static/theme.js").status_code == 200
    assert client.get("/static/ikona-clock.svg").headers["content-type"].startswith("image/svg+xml")


# --- ekran Zadania --------------------------------------------------------------------------------


def test_tasks_screen_and_filters(tmp_path, items):
    client, _, settings = logged_in(tmp_path)
    assert "Bot jeszcze nie odczytał zadań z Jiry." in client.get("/zadania").text
    with_items(settings, items)
    page = client.get("/zadania")
    assert page.status_code == 200
    text = page.text
    assert "Do akceptacji" in text and ACCEPT_KEY in text and "Sprawdzić nowe karty w testach" in text
    assert "R1-01" in text and "Z1 " not in text  # domyślnie tylko otwarte (Z1 – Gotowe)
    assert ">Damian<" not in text  # o koordynacji panel pisze „koordynacja”
    assert text.count(">wszyscy</option>") == 1 and text.count(">wszystkie</option>") == 3  # osoba · status, obszar, rodzaj
    assert "… – …" not in text  # zadanie bez okna: samo „–”
    overdue = client.get("/zadania?flaga=overdue").text
    assert "R2-01" in overdue and "R1-01" not in overdue
    blocked = client.get("/zadania?flaga=blocked").text
    assert "U10" in blocked and "R1-01" not in blocked
    assert "R1-01" in client.get("/zadania?q=r1-01").text and "R2-01" not in client.get("/zadania?q=r1-01").text
    done = client.get("/zadania?status=done").text
    assert "Z1" in done and "R1-01" not in done
    decisions = client.get("/zadania?typ=decision").text
    assert "U19" in decisions and "R1-01" not in decisions
    area = client.get("/zadania?obszar=R2").text
    assert "R2-01" in area and "R1-01" not in area
    # pulpit liczy to samo
    overview = client.get("/").text
    assert 'href="/zadania?flaga=accept"' in overview and "Po terminie: <strong>1</strong>" in overview
    # szczegóły zadania
    r101 = next(k for k, i in items.items() if i.plan_id == "R1-01")
    detail = client.get(f"/zadania/{r101}").text
    assert "Szybkie akcje" in detail and "Oznacz jako Gotowe" in detail and "Zablokuj" in detail
    assert "https://test.atlassian.net/browse/" + r101 in detail
    assert client.get("/zadania/PROJ-99999").status_code == 404
    client.get("/jezyk/en")
    assert "Waiting for acceptance" in client.get("/zadania").text


def test_accept_and_actions_go_through_bot_queue(tmp_path, items):
    client, _, settings = logged_in(tmp_path)
    with_items(settings, items)
    csrf = page_csrf(client, "/zadania")
    base = {"csrf": csrf, "key": ACCEPT_KEY, "action": "accept", "back": "list"}

    # błędy – nic nie trafia do bota
    bad = client.post("/zadania/akcja", data=base | {"person": "Damian", "window": "01/2027–02/2027"})
    assert bad.status_code == 400 and "Wybierz osobę z zespołu." in bad.text
    no_window = client.post("/zadania/akcja", data=base | {"person": "Tomek"})
    assert no_window.status_code == 400 and "nie ma terminu" in no_window.text
    wrong_window = client.post("/zadania/akcja", data=base | {"person": "Tomek", "window": "13/2027"})
    assert wrong_window.status_code == 400
    r101 = next(k for k, i in items.items() if i.plan_id == "R1-01")
    forbidden = client.post("/zadania/akcja", data={"csrf": csrf, "key": r101, "action": "blocked", "reason": "Stawka 100 zł"})
    assert forbidden.status_code == 400 and "Tym się nie zajmuję" in forbidden.text
    no_reason = client.post("/zadania/akcja", data={"csrf": csrf, "key": r101, "action": "move", "month": "02/2027"})
    assert no_reason.status_code == 400 and "Podaj powód." in no_reason.text
    unblock = client.post("/zadania/akcja", data={"csrf": csrf, "key": r101, "action": "unblock"})
    assert unblock.status_code == 400 and "nie jest zablokowane" in unblock.text
    assert client.post("/zadania/akcja", data=base | {"csrf": "zly", "person": "Tomek"}).status_code == 403
    assert client.post("/zadania/akcja", data={"csrf": csrf, "key": "PROJ-1", "action": "kasuj"}).status_code in (303, 400)
    assert requests(settings) == []

    # poprawna akceptacja i akcja – prośby do bota z loginem, wpis w dzienniku
    ok = client.post("/zadania/akcja", data=base | {"person": "Tomek", "window": "01/2027–02/2027"})
    assert ok.status_code == 303 and ok.headers["location"].startswith("/zadania?prosba=")
    move = client.post("/zadania/akcja", data={"csrf": csrf, "key": r101, "action": "move", "month": "02/2027",
                                               "reason": "więcej modeli do sprawdzenia"})
    assert move.status_code == 303 and move.headers["location"].startswith(f"/zadania/{r101}?prosba=")
    queued = {r["args"]["action"]: r for r in requests(settings)}
    assert queued["accept"]["kind"] == "task" and queued["accept"]["who"] == "admin"
    assert queued["accept"]["args"] == {"action": "accept", "ref": ACCEPT_KEY, "person": "Tomek", "window": "01/2027–02/2027"}
    assert queued["move"]["args"] == {"action": "move", "ref": r101, "month": "02/2027", "reason": "więcej modeli do sprawdzenia"}
    pending = client.get(ok.headers["location"]).text
    assert "data-poll=" in pending
    history = client.get("/historia").text
    assert "prośba do bota" in history and f"zadanie #{queued['accept']['id']} · Akceptuj · {ACCEPT_KEY}" in history


def test_obsolete_from_panel(tmp_path, items):
    """„Nieaktualne”: karta przy otwartym i przy Gotowym, osobny status w filtrze, z powrotem tylko „Wróć do zadania”."""
    client, _, settings = logged_in(tmp_path)
    data = bot_items(items)
    r101, r102 = (next(k for k, i in data.items() if i.plan_id == ref) for ref in ("R1-01", "R1-02"))
    done = next(k for k, i in data.items() if i.kind == "decision" and i.done)
    data[r102] = replace(data[r102], status="done", labels=[*data[r102].labels, "nieaktualne"])
    store = Store(settings.bot_db)
    store.save_items("last", data)
    store.close()

    for key in (r101, done):  # otwarte i już zamknięte
        page = client.get(f"/zadania/{key}").text
        assert "Oznacz jako nieaktualne" in page and 'name="action" value="obsolete"' in page
    page = client.get(f"/zadania/{r102}").text
    assert "To zadanie jest nieaktualne: zamknięte, ale nie liczy się jako zrobione." in page and "ts-obsolete" in page
    assert "Wróć do zadania" in page and 'value="obsolete"' not in page and 'value="done"' not in page

    listed = client.get("/zadania?status=obsolete").text
    assert '<option value="obsolete" selected>Nieaktualne</option>' in listed
    assert f'href="/zadania/{r102}"' in listed and f'href="/zadania/{done}"' not in listed
    listed = client.get("/zadania?status=done").text
    assert f'href="/zadania/{r102}"' not in listed and f'href="/zadania/{done}"' in listed
    assert f'href="/zadania/{r102}"' not in client.get("/zadania").text  # domyślnie tylko otwarte

    csrf = page_csrf(client, f"/zadania/{r101}")
    base = {"csrf": csrf, "action": "obsolete"}
    no_reason = client.post("/zadania/akcja", data=base | {"key": r101, "reason": "  "})
    assert no_reason.status_code == 400 and "Podaj powód." in no_reason.text
    forbidden = client.post("/zadania/akcja", data=base | {"key": r101, "reason": "Stawka 100 zł"})
    assert forbidden.status_code == 400 and "Tym się nie zajmuję" in forbidden.text
    again = client.post("/zadania/akcja", data=base | {"key": r102, "reason": "drugi raz"})
    assert again.status_code == 400
    assert client.post("/zadania/akcja", data={"csrf": csrf, "action": "done", "key": r102}).status_code == 400
    assert client.post("/zadania/akcja", data={"csrf": csrf, "action": "in_progress", "key": done}).status_code == 400
    assert requests(settings) == []

    assert client.post("/zadania/akcja", data=base | {"key": r101, "reason": " zakres  odpadł "}).status_code == 303
    assert client.post("/zadania/akcja", data=base | {"key": done, "reason": "odpada"}).status_code == 303
    assert client.post("/zadania/akcja", data={"csrf": csrf, "action": "in_progress", "key": r102}).status_code == 303
    assert [r["args"] for r in sorted(requests(settings), key=lambda r: r["id"])] == [
        {"action": "obsolete", "ref": r101, "reason": "zakres odpadł"},
        {"action": "obsolete", "ref": done, "reason": "odpada"},
        {"action": "in_progress", "ref": r102},
    ]
    assert f"· Oznacz jako nieaktualne · {r101}" in client.get("/historia").text
    client.get("/jezyk/en")
    assert "This task is obsolete: closed, but not counted as done." in client.get(f"/zadania/{r102}").text


def test_proposal_can_be_closed_as_done(tmp_path, items):
    """Propozycja zrobiona od ręki: obok „Akceptuj” i „Odrzuć” jest „Oznacz jako Gotowe”."""
    client, _, settings = logged_in(tmp_path)
    with_items(settings, items)
    page = client.get(f"/zadania/{ACCEPT_KEY}").text
    assert 'value="accept"' in page and "/odrzuc" in page and 'name="action" value="done"' in page
    assert 'value="blocked"' not in page and 'value="obsolete"' not in page
    sent = client.post("/zadania/akcja", data={"csrf": page_csrf(client, f"/zadania/{ACCEPT_KEY}"), "key": ACCEPT_KEY,
                                               "action": "done", "comment": "zrobione od ręki"})
    assert sent.status_code == 303
    assert requests(settings)[0]["args"] == {"action": "done", "ref": ACCEPT_KEY, "comment": "zrobione od ręki"}


def test_rows_show_each_person_once(cfg, plan, items):
    """Decyzja z przypisaną osobą i „Wsparciem”: osoba ze wsparcia nie powtarza się w „Odpowiada”."""
    from app.panel.tasks import build_rows
    from app.people import People

    people = People(cfg, plan)
    rows = build_rows(people, items, date(2026, 12, 1), "koordynacja")
    with_support = [r for r in rows if r.item.kind == "decision" and r.support]
    assert with_support
    for row in with_support:
        assert not set(row.owners) & set(row.support) or row.owners == row.support, row.item.ref
    assert all("Damian" not in r.owners + r.support + [r.leader] for r in rows)


# --- odrzucenie propozycji i kto ją zgłosił --------------------------------------------------------


def test_proposer_shown_and_reject_needs_confirmation(tmp_path, items):
    client, _, settings = logged_in(tmp_path)
    with_items(settings, items)
    page = client.get("/zadania").text
    assert "zgłasza: <strong>Tomek</strong>" in page
    assert f'href="/zadania/{ACCEPT_KEY}/odrzuc"' in page and ">Odrzuć<" in page.replace("</svg>", ">")
    detail = client.get(f"/zadania/{ACCEPT_KEY}").text
    assert "<dt>Zgłasza</dt><dd>Tomek</dd>" in detail and f'href="/zadania/{ACCEPT_KEY}/odrzuc"' in detail

    confirm = client.get(f"/zadania/{ACCEPT_KEY}/odrzuc")
    assert confirm.status_code == 200
    text = confirm.text
    assert "Odrzucić propozycję?" in text and "etykietą „odrzucone”" in text and "nic się nie usuwa" in text
    assert "Tomek dostanie wiadomość na Discordzie" in text and 'name="confirmed" value="1"' in text
    r101 = next(k for k, i in items.items() if i.plan_id == "R1-01")
    assert client.get(f"/zadania/{r101}/odrzuc").status_code == 409  # to nie jest propozycja
    assert client.get("/zadania/PROJ-99999/odrzuc").status_code == 404

    csrf = page_csrf(client, f"/zadania/{ACCEPT_KEY}/odrzuc")
    base = {"csrf": csrf, "key": ACCEPT_KEY, "action": "reject", "back": "list"}
    # bez potwierdzenia (np. bez JavaScriptu albo sklejony formularz) – tylko strona potwierdzenia
    unconfirmed = client.post("/zadania/akcja", data=base | {"reason": "dubel"})
    assert unconfirmed.status_code == 200 and "Odrzucić propozycję?" in unconfirmed.text
    forbidden = client.post("/zadania/akcja", data=base | {"confirmed": "1", "reason": "za 300 zł"})
    assert forbidden.status_code == 400 and "Tym się nie zajmuję" in forbidden.text and "za 300 zł" in forbidden.text
    not_proposal = client.post("/zadania/akcja", data={"csrf": csrf, "key": r101, "action": "reject", "confirmed": "1"})
    assert not_proposal.status_code == 409 and "nie czeka na akceptację" in not_proposal.text
    assert requests(settings) == []

    ok = client.post("/zadania/akcja", data=base | {"confirmed": "1", "reason": "  Robi to już R4-02. "})
    assert ok.status_code == 303 and ok.headers["location"].startswith("/zadania?prosba=")
    queued = requests(settings)
    assert [(r["kind"], r["who"], r["args"]) for r in queued] == [
        ("task", "admin", {"action": "reject", "ref": ACCEPT_KEY, "reason": "Robi to już R4-02."})
    ]
    assert f"zadanie #{queued[0]['id']} · Odrzuć · {ACCEPT_KEY}" in client.get("/historia").text

    client.get("/jezyk/en")
    page = client.get("/zadania").text
    assert "proposed by: <strong>Tomek</strong>" in page
    text = client.get(f"/zadania/{ACCEPT_KEY}/odrzuc").text
    assert "Reject this proposal?" in text and "Tomek gets a Discord message" in text


def test_reject_note_for_guest_coordination_and_unknown(tmp_path, items):
    client, _, settings = logged_in(tmp_path)
    data = bot_items(items)
    notes = {
        "PROJ-901": "Dodane 18/12/2026 przez Discord: Ola (@ola.k). Czeka na akceptację (/akceptuj – może każdy z zespołu).",
        "PROJ-902": "Added 18/12/2026 via Discord: Damian. Waiting for acceptance (/accept – anyone on the team).",
        "PROJ-903": "Opis bez dopisku bota.",
    }
    for key, note in notes.items():
        data[key] = replace(data[ACCEPT_KEY], key=key, description=note)
    store = Store(settings.bot_db)
    store.save_items("last", data)
    store.close()
    page = client.get("/zadania").text
    assert "zgłasza: <strong>Ola (@ola.k)</strong>" in page and "zgłasza: <strong>koordynacja</strong>" in page
    assert ">Damian<" not in page
    assert "Ola (@ola.k) nie ma w konfiguracji bota" in client.get("/zadania/PROJ-901/odrzuc").text
    assert "Propozycję dodała koordynacja, więc wiadomości nie będzie." in client.get("/zadania/PROJ-902/odrzuc").text
    assert "Nie wiadomo, kto dodał tę propozycję" in client.get("/zadania/PROJ-903/odrzuc").text
