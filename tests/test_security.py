"""Zabezpieczenia sprawdzone w audycie z 24/12/2026: dane od ludzi (tytuły, nazwy) i żądania do panelu są tylko danymi."""

import re
import time
from dataclasses import replace
from datetime import date, datetime

import pytest
from openpyxl import load_workbook

from app.actions import ActionError, Result, parse_month, parse_window
from app.panel.web import MAX_BODY
from app.store import Store

from conftest import by_id
from panel_helpers import TZ, logged_in, make_client, page_csrf
from test_bot import FakeInteraction, run

EVIL = '"><img src=x onerror=alert(1)><script>alert(1)</script>'


# --- bot ----------------------------------------------------------------------------------


def test_titles_never_become_spreadsheet_formulas(service, tmp_path):
    key = by_id(service.items, "R1-01").key
    items = dict(service.items)
    items[key] = replace(items[key], summary='R1-01 =HYPERLINK("https://example.com","Otwórz")')
    book = load_workbook(service.reports.export_xlsx(tmp_path / "plan.xlsx", items))
    cells = [cell for sheet in book.worksheets for row in sheet.iter_rows() for cell in row]
    assert any(str(cell.value).startswith("=HYPERLINK") for cell in cells)  # tekst zostaje bez zmian
    assert not [cell.coordinate for cell in cells if cell.data_type == "f"]


def test_person_outside_config_cannot_pose_as_team_member(service):
    """Nazwę na serwerze Discorda każdy zmienia sam – osoba spoza config jest zawsze pokazana z nazwą konta."""
    seen = []

    async def check(bot):
        guest = FakeInteraction(999, roles=["zespol"], name="Bartek")
        guest.user.name = "gosc_123"
        await bot.execute(guest, "pomoc", lambda actor: seen.append(actor) or Result("ok"))
        member = FakeInteraction(service.cfg.people["Bartek"].discord_id, name="dowolna nazwa")
        await bot.execute(member, "pomoc", lambda actor: seen.append(actor) or Result("ok"))

    run(check, service)
    guest, member = seen
    assert guest.name == "Bartek (@gosc_123)" and not guest.known
    assert member.name == "Bartek" and member.known


def test_command_log_is_not_kept_forever(tmp_path):
    store = Store(tmp_path / "bot.db")
    store.log_command("Bartek", 1, "moje", datetime(2025, 1, 10, 9, 0, tzinfo=TZ))
    store.log_command("Bartek", 1, "moje", datetime(2026, 11, 30, 9, 0, tzinfo=TZ))
    store.purge(datetime(2026, 12, 1, tzinfo=TZ).date(), 90)
    assert [row[0][:10] for row in store._execute("SELECT ts FROM command_log")] == ["2026-11-30"]
    store.close()


# --- panel ---------------------------------------------------------------------------------


def test_panel_shows_foreign_text_as_text(tmp_path, items):
    client, _, settings = logged_in(tmp_path)
    key = next(k for k, i in items.items() if i.plan_id == "R1-01")
    evil = {k: replace(i, summary=f"{i.summary} {EVIL}", description=EVIL) for k, i in items.items()}
    evil[key] = replace(evil[key], labels=["do-akceptacji", EVIL])
    store = Store(settings.bot_db)
    store.save_items("last", evil)
    store.set_json("panel_status", {"version": EVIL, "updated": "2026-12-01T10:00:00+01:00", "mode": EVIL,
                                    "errors": [EVIL], "config": {"error": EVIL, "restart_pending": [EVIL]}})
    number = store.add_panel_request("task", {"action": "done", "ref": key, "comment": EVIL}, "admin", settings.clock())
    store.finish_panel_request(number, "done", {"text": f"**x** [a](https://example.com/\"onmouseover=alert(1)) {EVIL}"},
                               settings.clock())
    store.close()
    paths = ["/", "/zadania", f"/zadania/{key}", f"/zadania/{key}?prosba={number}", "/tryb", "/historia", "/jira",
             f"/zadania?q={EVIL}&osoba={EVIL}", f"/harmonogram?ok=restart&keys={EVIL}"]
    for path in paths:
        page = client.get(path)
        assert page.status_code == 200, path
        assert "<script>alert" not in page.text and "<img src=x" not in page.text, path
        assert not re.search(r'<[^>]*"onmouseover', page.text), path


def test_panel_rejects_oversized_requests(tmp_path):
    client, _, _ = make_client(tmp_path)
    too_big = b"login=" + b"a" * MAX_BODY
    headers = {"Content-Type": "application/x-www-form-urlencoded"}
    assert client.post("/logowanie", content=too_big, headers=headers).status_code == 413

    def chunks():  # bez nagłówka Content-Length
        for _ in range(MAX_BODY // 50_000 + 2):
            yield b"a" * 50_000

    assert client.post("/logowanie", content=chunks(), headers=headers).status_code == 413
    assert client.get("/logowanie").status_code == 200


def test_panel_odd_numbers_and_redirects(tmp_path):
    client, _, _ = logged_in(tmp_path)
    huge = "9" * 40
    for value in ("²", huge, "-1", "0x10", ""):
        assert client.get("/historia", params={"wersja": value}).status_code == 200
        assert client.get("/", params={"prosba": value}).status_code == 200
    assert client.get(f"/prosba/{huge}").status_code in (404, 422)
    token = page_csrf(client, "/osoby")
    bad = client.post("/osoby", data={"csrf": token, "p-count": "dużo", "l-count": huge})
    assert bad.status_code == 400
    restore = client.post("/historia/przywroc", data={"csrf": token, "id": huge, "password": "x"})
    assert restore.status_code in (303, 400)
    for target in ("//example.com", "/\\example.com", "https://example.com", "/\t/example.com", "\\\\example.com"):
        location = client.get("/jezyk/en", params={"next": target}).headers["location"]
        assert location.startswith("/") and not re.match(r"/[/\\\t]", location), target
        sent = client.post("/prosba", data={"csrf": token, "kind": "brak", "next": target}).headers["location"]
        assert sent.startswith("/") and not re.match(r"/[/\\\t]", sent), target


def test_static_files_only(tmp_path):
    client, _, _ = make_client(tmp_path)
    for path in ("/static/../web.py", "/static/..%2fweb.py", "/static/%2e%2e/%2e%2e/config.py", "/static//etc/passwd"):
        assert client.get(path).status_code == 404


def test_month_window_reads_spaces_and_does_not_choke_on_them():
    window = (date(2027, 2, 1), date(2027, 3, 31))
    for text in ("02/2027–03/2027", " 02/2027 - 03/2027 ", "02/2027\t—\n03/2027", "2/2027 – 3/2027"):
        assert parse_window(text) == window, text
    assert parse_window(" 02/2027 ") == (date(2027, 2, 1), date(2027, 2, 28)) and parse_month(" 02/2027 ") == date(2027, 2, 1)
    start = time.perf_counter()
    for text in ("x" + " " * 200_000 + "x", " " * 200_000, "-" * 200_000):
        with pytest.raises(ActionError):
            parse_window(text)
    assert time.perf_counter() - start < 2  # dawniej czas rósł z kwadratem długości: minuty
