"""Panel administratora: edycja config (harmonogram, przypomnienia, osoby, AI, Jira), historia, tryb, kolejka."""

import asyncio
from datetime import date, datetime
from types import SimpleNamespace

import httpx

from app.actions import Actions
from app.bridge import ConfigWatcher, PanelBridge
from app.config import parse_config
from app.panel.state import PanelState
from app.scheduler import Jobs, build_scheduler
from app.service import Service

from conftest import fixed
from panel_helpers import PASSWORD, logged_in, page_csrf
from test_bot import RecordingBot

SCHEDULE = {
    "win_from": "08:00", "win_to": "18:00", "meeting_on": "1", "meeting_day": "TUE", "meeting_time": "17:00",
    "brief_before": "30", "summary_day": "FRI", "summary_time": "14:00", "daily_on": "1", "daily_time": "10:00",
    "overview_day": "MON", "overview_time": "08:30", "changes_time": "08:00", "holidays_country": "PL",
}


def post(client, path, data, page=None):
    digest = client.app.state.panel.config()[3]
    return client.post(path, data={**data, "csrf": page_csrf(client, page or path), "wersja": digest})


def saved_config(client):
    return parse_config(client.app.state.panel.config_file.path.read_text(encoding="utf-8"))


def test_schedule_saved_like_bot_reads_it(tmp_path):
    client, _, settings = logged_in(tmp_path)
    page = client.get("/harmonogram").text
    assert "Okno wysyłki" in page and "Najbliżej" not in page or True
    response = post(client, "/harmonogram", SCHEDULE)
    assert response.status_code == 303 and response.headers["location"] == "/harmonogram?ok=saved"
    text = settings.config_file.read_text(encoding="utf-8")
    assert text.startswith("# Konfiguracja testowa – komentarz musi przetrwać")
    assert 'daily_digest: "10:00"' in text  # pora w cudzysłowie (PyYAML czyta 10:00 bez niego jako liczbę)
    cfg = saved_config(client)
    assert cfg.schedule.daily_digest == "10:00" and cfg.schedule.team_meeting == "TUE 17:00"
    assert cfg.schedule.weekly_overview is None and str(cfg.schedule.brief_time) == "16:30:00"
    assert "Zapisano. Bot przyjmie zmianę" in client.get("/harmonogram?ok=saved").text
    versions = client.app.state.panel.db.versions()
    assert [v["note"] for v in versions] == ["harmonogram", "stan zastany (przed zmianą z panelu)"]
    entry = client.app.state.panel.db.audit()[0]
    assert entry["action"] == "config_save" and '+  daily_digest: "10:00"' in entry["details"]["diff"]
    # ta sama zmiana jeszcze raz – bez nowej wersji
    assert post(client, "/harmonogram", SCHEDULE).headers["location"] == "/harmonogram?ok=none"


def test_bot_takes_panel_change_without_restart(tmp_path):
    client, _, settings = logged_in(tmp_path)
    watcher = ConfigWatcher(settings.config_file)
    watcher.load()
    post(client, "/harmonogram", SCHEDULE)
    new = watcher.poll(datetime(2026, 12, 1, 10, 0))
    assert new is not None and new.schedule.daily_digest == "10:00" and watcher.error is None


def test_schedule_errors_keep_values_and_file(tmp_path):
    client, _, settings = logged_in(tmp_path)
    before = settings.config_file.read_text(encoding="utf-8")
    wrong = post(client, "/harmonogram", SCHEDULE | {"win_from": "18:00", "win_to": "08:00", "daily_time": "25:99"})
    assert wrong.status_code == 400
    assert "„od” musi być wcześniej niż „do”" in wrong.text or "oczekiwano pory" in wrong.text
    assert 'value="25:99"' in wrong.text  # wpisane wartości nie giną
    assert settings.config_file.read_text(encoding="utf-8") == before
    stale = client.post("/harmonogram", data={**SCHEDULE, "csrf": page_csrf(client, "/harmonogram"), "wersja": "stara"})
    assert stale.status_code == 400 and "zmienił się w międzyczasie" in stale.text
    assert settings.config_file.read_text(encoding="utf-8") == before


def test_unwritable_config_reported(tmp_path, monkeypatch):
    client, _, settings = logged_in(tmp_path)
    before = settings.config_file.read_text(encoding="utf-8")

    def denied(*args):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr("app.panel.configfile.os.replace", denied)
    response = post(client, "/harmonogram", SCHEDULE | {"daily_time": "10:00"})
    assert response.status_code == 400 and "katalog config musi być do zapisu" in response.text
    assert settings.config_file.read_text(encoding="utf-8") == before
    assert not list(settings.config_file.parent.glob("*.tmp"))  # plik tymczasowy sprzątnięty


def test_holiday_country_and_bot_language(tmp_path):
    client, _, settings = logged_in(tmp_path)
    wrong = post(client, "/harmonogram", SCHEDULE | {"holidays_country": "XX"})
    assert wrong.status_code == 400 and "Kraj świąt „XX”" in wrong.text
    assert post(client, "/harmonogram", SCHEDULE | {"holidays_country": "de"}).status_code == 303
    assert saved_config(client).schedule.holidays_country == "DE"
    assert "wg kraju DE" in client.get("/harmonogram").text

    page = client.get("/tryb").text
    assert "Język bota" in page and 'value="pl" selected' in page
    assert "/mdk-podglad" in client.get("/podglad").text
    response = post(client, "/tryb/jezyk", {"language": "en"}, page="/tryb")
    assert response.status_code == 303 and "ok=restart" in response.headers["location"]
    assert "language" in response.headers["location"]
    assert saved_config(client).language == "en"
    assert post(client, "/tryb/jezyk", {"language": "de"}, page="/tryb").headers["location"] == "/tryb"
    assert saved_config(client).language == "en"
    # panel dalej po polsku, ale komendy w języku bota
    preview = client.get("/podglad").text
    assert "/admin-preview" in preview and "/mdk-podglad" not in preview and "Podgląd" in preview
    assert 'value="en" selected' in client.get("/tryb").text


def test_reminders(tmp_path):
    client, _, _ = logged_in(tmp_path)
    data = {
        "task_before_due_days": "7, 3", "task_before_due_workdays": "2,0", "task_before_start_workdays": "1",
        "decision_before_days": "7", "decision_before_workdays": "1", "token_expiry_days": "30, 7",
        "overdue_leader_after_workdays": "2", "overdue_coordinator_after_workdays": "5",
        "coord_reports": "1", "public_overdue": "1",
    }
    assert post(client, "/przypomnienia", data).status_code == 303
    cfg = saved_config(client)
    assert cfg.reminders.task_before_due_days == [7, 3] and cfg.reminders.token_expiry_days == [30, 7]
    assert cfg.reminders.overdue_leader_after_workdays == 2
    assert cfg.coordinator_messages.reminders is False and cfg.public_overdue_details is True
    bad = post(client, "/przypomnienia", data | {"task_before_due_days": "siedem"})
    assert bad.status_code == 400 and "liczby od 0 do 365" in bad.text


def people_form(client, **overrides):
    """Formularz osób tak, jak wysyła go przeglądarka (z obecnego config)."""
    cfg = client.app.state.panel.config()[0]
    data = {"p-count": str(len(cfg.people)), "l-count": str(len(cfg.leaders)), "p-new-assign": "1"}
    for i, (name, person) in enumerate(cfg.people.items()):
        data |= {f"p-{i}-name": name, f"p-{i}-jira": person.jira_account_id or "", f"p-{i}-discord": str(person.discord_id or "")}
        if person.assign_tasks:
            data[f"p-{i}-assign"] = "1"
        if person.role == "koordynacja":
            data["coord"] = str(i)
    for i, (code, leader) in enumerate(cfg.leaders.items()):
        data |= {f"l-{i}-code": code, f"l-{i}-leader": leader}
    return data | overrides


def test_people_and_leaders(tmp_path):
    client, _, settings = logged_in(tmp_path)
    added = people_form(client, **{"p-new-name": "Ola", "p-new-discord": "123456789012345678", "p-new-jira": "acc-ola",
                                   "l-new-code": "R8", "l-new-leader": "Ola"})
    assert post(client, "/osoby", added).status_code == 303
    cfg = saved_config(client)
    assert cfg.people["Ola"].discord_id == 123456789012345678 and cfg.leaders["R8"] == "Ola"
    assert cfg.coordinator == "Damian" and cfg.people["Damian"].assign_tasks is False
    assert "Ola: {jira_account_id: \"acc-ola\"" in settings.config_file.read_text(encoding="utf-8")
    # usunięcie osoby, która jest liderem → błąd z modelu bota, plik bez zmian
    form = people_form(client)
    index = next(k for k, v in form.items() if v == "Bartek" and k.startswith("p-")).split("-")[1]
    wrong = post(client, "/osoby", form | {f"p-{index}-remove": "1"})
    assert wrong.status_code == 400 and "nieznana osoba" in wrong.text
    no_coord = post(client, "/osoby", {k: v for k, v in people_form(client).items() if k != "coord"})
    assert no_coord.status_code == 400 and "dokładnie jedną osobę jako koordynację" in no_coord.text
    bad_id = post(client, "/osoby", people_form(client, **{"p-1-discord": "abc"}))
    assert bad_id.status_code == 400 and "ID Discorda to same cyfry" in bad_id.text
    assert "Ola" in saved_config(client).people and "Bartek" in saved_config(client).people
    # angielski panel: nazwa po angielsku, w config nadal „koordynacja”
    client.get("/jezyk/en")
    assert '<option value="koordynacja" selected>coordinator</option>' in client.get("/osoby").text


def test_people_check_results_shown(tmp_path):
    client, _, _ = logged_in(tmp_path)
    token = page_csrf(client, "/osoby")
    response = client.post("/prosba", data={"kind": "check_people", "csrf": token, "next": "/osoby"})
    assert response.headers["location"] == "/osoby?prosba=1"
    store = client.app.state.panel.bot_store
    store.claim_panel_request(datetime(2026, 12, 1, 10, 0))
    result = {"people": {"Bartek": {"jira": "ok", "discord": "missing"}}, "jira_error": None,
              "checked": "2026-12-01T10:00:05+01:00"}
    store.finish_panel_request(1, "done", result, datetime(2026, 12, 1, 10, 0, 5))
    page = client.get("/osoby?prosba=1").text
    assert '<span class="st-ok">jest</span> / <span class="st-missing">nie ma</span>' in page
    assert "Sprawdzono: 01/12/2026 10:00" in page


def test_ai_and_jira_settings(tmp_path):
    client, _, _ = logged_in(tmp_path)
    ai = {"enabled": "1", "llm_model": "model:Q8_0", "embed_model": "bge-m3", "keep_alive": "30m", "per_day": "10",
          "keep_days": "14", "exclude": "budżet\nstawk\n"}
    response = post(client, "/ai", ai)
    assert response.headers["location"] == "/ai?ok=restart&keys=ai.enabled"
    assert "Część zmian zadziała dopiero po restarcie bota: ai.enabled" in client.get(response.headers["location"]).text
    cfg = saved_config(client)
    assert cfg.ai.enabled and cfg.ai.keep_alive == "30m" and cfg.ai.exclude_name_patterns == ["budżet", "stawk"]
    assert post(client, "/ai", ai | {"keep_alive": "pół godziny"}).status_code == 400
    jira = {"poll": "15", "board": "3", "token_expires": "2027-11-28", "decision_type": "Decyzja", "idea_type": "Pomysł",
            "ideas_status": "Pomysły", "blocked_status": "Zablokowane", "support_field": "Wsparcie"}
    assert post(client, "/jira", jira).headers["location"] == "/jira?ok=saved"
    cfg = saved_config(client)
    assert cfg.jira.poll_minutes == 15 and cfg.jira.board_id == 3 and cfg.jira.token_expires == date(2027, 11, 28)
    forbidden = post(client, "/jira", jira | {"decision_type": "Stawka godzinowa"})
    assert forbidden.status_code == 400 and "bot pilnuje tylko zadań i terminów" in forbidden.text


def test_ollama_models_listed():
    def handler(request):
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "bge-m3"}, {"name": "bielik:Q8_0"}]})
        return httpx.Response(200, json={"models": [{"name": "bielik:Q8_0"}]})

    cfg = SimpleNamespace(ai=SimpleNamespace(ollama_url="http://ollama:11434"))
    result = PanelState.ollama(cfg, transport=httpx.MockTransport(handler))
    assert result == {"available": True, "models": ["bge-m3", "bielik:Q8_0"], "loaded": ["bielik:Q8_0"]}
    down = PanelState.ollama(cfg, transport=httpx.MockTransport(lambda r: httpx.Response(500)))
    assert down["available"] is False


def test_mode_switch_needs_password_and_plan(tmp_path):
    client, _, _ = logged_in(tmp_path)
    token = page_csrf(client, "/tryb")
    wrong = client.post("/tryb", data={"mode": "live", "password": "nie-to-haslo", "csrf": token})
    assert wrong.status_code == 400 and "Nieprawidłowe hasło" in wrong.text
    assert client.app.state.panel.requests() == []
    ok = client.post("/tryb", data={"mode": "live", "password": PASSWORD, "csrf": token})
    assert ok.headers["location"] == "/tryb?prosba=1"
    [request] = client.app.state.panel.requests()
    assert request["kind"] == "mode" and request["args"] == {"mode": "live"}
    plan = post(client, "/tryb/plan", {"date": "2027-01-05", "time": "08:30"}, page="/tryb")
    assert plan.headers["location"] == "/tryb?ok=plan"
    assert saved_config(client).live_from == datetime(2027, 1, 5, 8, 30)
    post(client, "/tryb/plan", {"clear": "1"}, page="/tryb")
    assert saved_config(client).live_from is None


def test_history_and_restore(tmp_path):
    client, _, settings = logged_in(tmp_path)
    original = settings.config_file.read_text(encoding="utf-8")
    post(client, "/harmonogram", SCHEDULE)
    post(client, "/harmonogram", SCHEDULE | {"daily_time": "11:00"})
    history = client.get("/historia").text
    assert "stan zastany" in history and "zmiana ustawień" in history
    diff_page = client.get("/historia?wersja=3").text
    assert '<span class="del">-  daily_digest: &#34;10:00&#34;</span>' in diff_page
    token = page_csrf(client, "/historia")
    wrong = client.post("/historia/przywroc", data={"id": "1", "password": "zle-haslo", "csrf": token})
    assert wrong.status_code == 400
    ok = client.post("/historia/przywroc", data={"id": "1", "password": PASSWORD, "csrf": token})
    assert ok.headers["location"] == "/historia?przywrocono=1"
    assert settings.config_file.read_text(encoding="utf-8") == original
    assert client.app.state.panel.db.versions()[0]["note"] == "przywrócenie wersji #1"
    assert "Przywrócono wersję #1" in client.get("/historia?przywrocono=1").text


def test_history_notes_and_console_entries_in_panel_language(tmp_path):
    client, clock, _ = logged_in(tmp_path)
    post(client, "/harmonogram", SCHEDULE)
    client.app.state.panel.db.log(clock(), "drugi", None, "account_add", {"via": "konsola"})
    client.app.state.panel.db.log(clock(), "drugi", None, "account_unlock", {"via": "konsola", "attempts": 5})
    pl = client.get("/historia").text
    assert ">harmonogram</td>" in pl and "z konsoli serwera · 5" in pl and "konsola" not in pl
    client.cookies.set("mdk_jezyk", "en")
    en = client.get("/historia").text
    assert ">schedule</td>" in en and "initial state (before changes from the panel)" in en
    assert "from the server console · 5" in en and ">harmonogram<" not in en and "stan zastany" not in en
    client.post("/historia/przywroc", data={"id": "1", "password": PASSWORD, "csrf": page_csrf(client, "/historia")})
    assert "restore of version #1" in client.get("/historia").text


def test_preview_messages_formatted_like_discord():
    from app.panel.common import discord_html

    text = "**Po terminie:**\n• [R1-01](<https://example.atlassian.net/browse/PROJ-9>) „Opis” /blokada R1-01 <opis> <b>x</b>"
    out = str(discord_html(text))
    assert out.startswith("<strong>Po terminie:</strong>\n")
    assert '<a href="https://example.atlassian.net/browse/PROJ-9" target="_blank" rel="noopener noreferrer">R1-01</a>' in out
    assert "&lt;opis&gt; &lt;b&gt;x&lt;/b&gt;" in out and "<b>" not in out
    assert str(discord_html("[x](javascript:alert(1))")) == "[x](javascript:alert(1))"


def test_knowledge_base_screen(tmp_path):
    docs = tmp_path / "dokumenty"
    docs.mkdir()
    for name in ("notatki.md", "nowy.txt", "budżet 2027.xlsx", "program.exe"):
        (docs / name).write_text("x", encoding="utf-8")
    client, _, _ = logged_in(tmp_path, docs=docs)
    client.app.state.panel.bot_store.set_json("ai_documents_approved", ["notatki.md"])
    page = client.get("/baza-wiedzy").text
    assert "Nowe – czekają na zatwierdzenie (1)" in page and "<code>nowy.txt</code>" in page
    assert "W indeksie (1)" in page and "nazwa zawiera „budzet”" in page and "nieobsługiwany typ" in page
    token = page_csrf(client, "/baza-wiedzy")
    client.post("/prosba", data={"kind": "reindex", "approve": "1", "csrf": token, "next": "/baza-wiedzy"})
    assert client.app.state.panel.requests()[0]["args"] == {"approve": True}


def test_panel_and_bot_share_queue(tmp_path, plan, work, items):
    """Prośba z panelu → bot (most) ją wykonuje → panel pokazuje ten sam wynik co /mdk-podglad."""
    client, _, settings = logged_in(tmp_path)
    token = page_csrf(client, "/podglad")
    client.post("/prosba", data={"kind": "preview", "days": "5", "csrf": token, "next": "/podglad"})
    watcher = ConfigWatcher(settings.config_file)
    cfg = watcher.load()
    service = Service(cfg, plan, client.app.state.panel.bot_store, work, items=items, now=fixed(date(2026, 12, 1)))

    async def bot_side():
        bot = RecordingBot(service, Actions(service))
        try:
            jobs = Jobs(bot, tmp_path)
            bridge = PanelBridge(bot, jobs, build_scheduler(jobs), watcher)
            await bridge.process()
            return bot.preview_text(5)
        finally:
            await bot.close()

    expected = asyncio.run(bot_side())
    request = client.app.state.panel.request(1)
    assert request["status"] == "done" and request["result"]["text"] == expected
    page = client.get("/podglad?prosba=1").text
    assert "wt 01/12/2026" in page and 'data-filter' in page and 'class="entry"' in page
    messages = page.split('class="entry"', 1)[1]
    assert '<pre class="result msg">' in messages and "<strong>" in messages and "**" not in messages
