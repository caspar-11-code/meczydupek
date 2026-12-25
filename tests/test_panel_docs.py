"""Ekran Baza wiedzy: wgrywanie, zastępowanie i usuwanie plików, ich stan w indeksie, droga plik → bot → odpowiedzi AI."""

import asyncio
import io
import os
import re
import sqlite3
import time
import unicodedata
import zipfile
from datetime import datetime

import pytest
import yaml
from docx import Document
from openpyxl import Workbook

from app.actions import Actions
from app.ai.assistant import Assistant
from app.ai.documents import APPROVED_KEY, INDEXED_KEY, read_plain
from app.ai.index import Index
from app.ai.ollama import OllamaError
from app.ai.reader import Unreadable, read_document
from app.bridge import ConfigWatcher, PanelBridge
from app.panel import docfiles
from app.panel.common import templates
from app.panel.i18n import translator
from app.panel.knowledge import MAX_REQUEST
from app.scheduler import Jobs, build_scheduler
from app.service import Service
from app.store import Store

from conftest import fixed
from panel_helpers import TZ, logged_in, make_client, page_csrf
from test_bot import RecordingBot
from test_bridge import TUESDAY
from test_client_ai import FakeLLM

SCREEN = "/baza-wiedzy"


@pytest.fixture
def docs(tmp_path):
    folder = tmp_path / "dokumenty"
    folder.mkdir()
    return folder


@pytest.fixture
def client(tmp_path, docs):
    return logged_in(tmp_path, docs=docs)[0]


def send(client, *files, follow=True, **fields):
    """Wgrywa pliki (nazwa, treść); domyślnie zwraca ekran, na który trafia przeglądarka."""
    answer = client.post(f"{SCREEN}/wgraj", data={"csrf": page_csrf(client, SCREEN), **fields},
                         files=[("files", (name, content)) for name, content in files])
    return client.get(answer.headers["location"]) if follow and answer.status_code == 303 else answer


def delete(client, name, **fields):
    return client.post(f"{SCREEN}/usun", data={"csrf": page_csrf(client, SCREEN), "name": name, **fields})


def names(folder):
    return sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file())


def states(client):
    st = client.app.state.panel
    return {f["name"]: f["state"] for f in st.documents(st.config()[0])["files"]}


def word_file(text="Detektor tekstu usuwamy."):
    buffer = io.BytesIO()
    document = Document()
    document.add_paragraph(text)
    document.save(buffer)
    return buffer.getvalue()


def sheet_file():
    buffer = io.BytesIO()
    book = Workbook()
    book.active["A1"] = "Zakres"
    book.save(buffer)
    return buffer.getvalue()


# --- wgrywanie --------------------------------------------------------------------------------------


def test_every_supported_type_is_saved_unchanged(client, docs):
    files = {"opis.docx": word_file(), "zakres.XLSX": sheet_file(), "wzór.pdf": b"%PDF-1.7\n%%EOF", "notatka ze spotkania.txt": "Zażółć".encode("cp1250"),
             "Lista.md": "﻿# Lista".encode(), "z notatnika.txt": "Zażółć".encode("utf-16")}
    page = send(client, *files.items()).text
    assert {p.name: p.read_bytes() for p in docs.iterdir()} == files
    assert set(states(client).values()) == {"new"} and page.count('data-doc="') == len(files)
    assert "Wynik wgrywania" in page and "zapisane" in page and "nie zapisano" not in page
    assert "Zatwierdź nowe i przebuduj" in page


@pytest.mark.parametrize("sent, saved", [
    ("../../../etc/notatka.txt", "notatka.txt"),
    ("C:\\Users\\ktoś\\Pulpit\\notatka.txt", "notatka.txt"),
    ("/docs/../notatka.txt", "notatka.txt"),
    ("  notatka .txt  ", "notatka .txt"),
    ("notatka\u00a0nowa.txt", "notatka nowa.txt"),
    (unicodedata.normalize("NFD", "żółw.txt"), "żółw.txt"),
    ("a.b.c.txt", "a.b.c.txt"),
])
def test_only_the_last_part_of_a_name_counts(client, docs, tmp_path, sent, saved):
    before = names(tmp_path)
    send(client, (sent, b"tekst"))
    assert names(docs) == [saved]
    assert [n for n in names(tmp_path) if n not in before] == [f"dokumenty/{saved}"]


@pytest.mark.parametrize("name", [
    "..", ".ukryty.txt", "~$notatka.docx", "a\u202etxt.txt", "a\u200bb.txt", "a\x07b.txt", "a\u2028b.txt", "CON.txt", "con .txt",
    "Com1.md", "COM¹.txt", "NUL.tar.txt", "a.txt:ukryty.txt", "a|b.txt", "a?.txt", "a*.txt", "<b>.txt", "a\"b.txt", "a" * 117 + ".txt",
    "ż" * 119 + ".txt", "bez rozszerzenia", "program.exe", "opis.txt.exe", "strona.html", "opis.txt.", "makra.docm", ".txt",
])
def test_bad_names_and_types_are_refused(docs, name):
    with pytest.raises(docfiles.Refused) as refused:
        docfiles.save(docs, name, io.BytesIO(b"tekst"), [], replace=True)
    assert refused.value.key in ("doc_bad_name", "doc_long_name", "doc_type") and names(docs) == []


def test_content_must_match_the_extension(client, docs, monkeypatch):
    bomb = io.BytesIO()
    with zipfile.ZipFile(bomb, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        archive.writestr("word/document.xml", b"0" * 200_000)
    monkeypatch.setattr(docfiles, "MAX_UNPACKED", 100_000)
    page = send(client, ("pusty.txt", b""), ("program.pdf", b"MZ" * 900), ("arkusz.docx", sheet_file()), ("tekst.docx", b"tekst"),
                ("obraz.txt", b"\x89PNG\r\n\x00\x00"), ("bomba.docx", bomb.getvalue()), ("dobry.txt", b"tekst")).text
    assert names(docs) == ["dobry.txt"]
    assert page.count("nie zapisano") == 6 and "pusty.txt: plik jest pusty" in page
    assert page.count("zawartość nie pasuje do rozszerzenia") == 5


def test_file_names_never_become_code(client):
    page = send(client, ("<x-obcy onclick='1'>\".txt", b"tekst"), ("{{7*7}}.exe", b"tekst")).text
    assert "<x-obcy" not in page and "&lt;x-obcy" in page and "{{7*7}}.exe" in page
    source = '{% import "_docs.html" as d %}{{ d.row(file, t, "pl", "token", True) }}{{ d.approve([file.name], t, "token") }}'
    file = {"name": "\"><x-obcy>.txt", "size": 1, "modified": None, "state": "skipped", "fragments": None, "why": "<x-obcy>"}
    row = templates.env.from_string(source).render(file=file, t=translator("pl"))
    assert "<x-obcy" not in row and row.count("&lt;x-obcy&gt;") == 8


def test_file_names_the_bot_skips_are_refused_with_the_reason(client, docs):
    page = send(client, ("Budżet 2027.xlsx", sheet_file())).text
    assert names(docs) == [] and "w nazwie jest „budzet”, a takich plików bot nie czyta" in page


def test_an_existing_file_is_replaced_only_when_asked(client, docs):
    client.app.state.panel.bot_store.set_json(APPROVED_KEY, ["Opis.md"])
    (docs / "Opis.md").write_bytes(b"stara")
    page = send(client, ("OPIS.MD", b"nowa"), ("drugi.txt", b"1"), ("Drugi.txt", b"2")).text
    assert (docs / "Opis.md").read_bytes() == b"stara" and (docs / "drugi.txt").read_bytes() == b"1"
    assert "taki plik już jest" in page and "drugi plik o tej samej nazwie w jednym wgrywaniu" in page
    page = send(client, ("OPIS.MD", b"nowa"), replace="1").text
    assert names(docs) == ["Opis.md", "drugi.txt"] and (docs / "Opis.md").read_bytes() == b"nowa"  # pisownia nazwy zostaje
    assert "zastąpione" in page and client.app.state.panel.bot_store.get_json(APPROVED_KEY) == ["Opis.md"]


def test_limits(client, docs, monkeypatch):
    monkeypatch.setattr(docfiles, "MAX_FILE", 10)
    monkeypatch.setattr(docfiles, "MAX_FILES", 3)
    monkeypatch.setattr(docfiles, "MAX_TOTAL", 25)
    page = send(client, ("duzy.txt", b"x" * 11), ("na styk.txt", b"x" * 10))
    assert names(docs) == ["na styk.txt"] and "za duży" in page.text
    many = send(client, *((f"{n}.txt", b"x") for n in range(4)))
    heavy = send(client, *((f"{n}.txt", b"x" * 9) for n in range(3)))
    swarm = send(client, *((f"{n}.txt", b"x") for n in range(16)))
    nothing = client.post(f"{SCREEN}/wgraj", data={"csrf": page_csrf(client, SCREEN)})
    assert [a.status_code for a in (many, heavy, swarm, nothing)] == [400] * 4 and names(docs) == ["na styk.txt"]
    assert "Za dużo naraz" in many.text and "Za dużo naraz" in heavy.text
    assert "Nie udało się odebrać plików" in swarm.text and "Wybierz co najmniej jeden plik" in nothing.text


def test_a_huge_request_is_cut_off_before_reading(client, docs):
    headers = {"content-type": "multipart/form-data; boundary=x", "content-length": str(MAX_REQUEST + 1)}
    assert client.post(f"{SCREEN}/wgraj", content=b"--x--", headers=headers).status_code == 413
    assert client.post("/ai", content=b"csrf=x", headers={"content-length": "1000001"}).status_code == 413  # reszta panelu: 1 MB


def test_only_a_signed_in_person_with_a_token_changes_files(tmp_path, client, docs):
    (docs / "opis.md").write_bytes(b"tekst")
    stranger = make_client(tmp_path, docs=docs)[0]
    for who, code in ((client, 403), (stranger, 303)):
        for path, form in ((f"{SCREEN}/wgraj", {"files": {"files": ("a.txt", b"a")}}), (f"{SCREEN}/usun", {})):
            for token in ({}, {"csrf": "zgadywany"}):
                answer = who.post(path, data={"name": "opis.md", "confirmed": "1", "replace": "1", **token}, **form)
                assert answer.status_code == code and (code == 403 or answer.headers["location"].startswith("/logowanie"))
    assert names(docs) == ["opis.md"] and client.app.state.panel.requests() == []


def test_a_failed_save_leaves_nothing_behind(client, docs, monkeypatch):
    def busy(source, target):
        raise PermissionError("plik otwarty w innym programie")

    (docs / "opis.md").write_bytes(b"stara")
    old, fresh = docs / f"{docfiles.TEMP_PREFIX}stary", docs / f"{docfiles.TEMP_PREFIX}swiezy"
    for path in (old, fresh):
        path.write_bytes(b"polowa pliku")
    os.utime(old, (time.time() - 7200,) * 2)
    with monkeypatch.context() as patch:
        patch.setattr(docfiles.os, "replace", busy)
        page = send(client, ("opis.md", b"nowa"), replace="1").text
    assert "serwer nie mógł zapisać pliku" in page and (docs / "opis.md").read_bytes() == b"stara"
    assert names(docs) == [fresh.name, "opis.md"]  # po przerwanym wgrywaniu sprząta dopiero stary plik: świeży może być w użyciu
    assert states(client) == {"opis.md": "new"}  # plików tymczasowych nie widać


def test_read_only_folder_is_explained(client, docs, monkeypatch):
    (docs / "opis.md").write_bytes(b"tekst")
    token = page_csrf(client, SCREEN)
    monkeypatch.setattr("app.panel.state.writable", lambda root: False)
    monkeypatch.setattr(docfiles, "writable", lambda root: False)
    page = client.get(SCREEN).text
    assert "Panel może ten katalog tylko czytać" in page and f"{SCREEN}/wgraj" not in page and f"{SCREEN}/usun" not in page
    assert client.post(f"{SCREEN}/wgraj", data={"csrf": token}, files={"files": ("a.txt", b"a")}).status_code == 400
    assert names(docs) == ["opis.md"]


def test_missing_folder_is_explained(tmp_path):
    client = logged_in(tmp_path, docs=tmp_path / "nie-ma")[0]
    page = client.get(SCREEN)
    assert page.status_code == 200 and "nie-ma" in page.text and f"{SCREEN}/wgraj" not in page.text
    assert client.post(f"{SCREEN}/wgraj", data={"csrf": page_csrf(client)}, files={"files": ("a.txt", b"a")}).status_code == 400


# --- usuwanie i dziennik ----------------------------------------------------------------------------


def test_deleting_asks_first_and_tells_the_bot(client, docs):
    (docs / "podkatalog").mkdir()
    for name in ("opis.md", "zostaje.md", "podkatalog/stary.txt", "program.exe"):
        (docs / name).write_bytes(b"tekst")
    page = client.get(SCREEN).text
    assert page.count("data-danger") == 4 and "Usunąć „opis.md” z serwera?" in page  # okno potwierdzenia w przeglądarce
    question = delete(client, "opis.md")  # bez JavaScriptu: osobna strona z pytaniem
    assert question.status_code == 200 and "Usunąć „opis.md” z serwera?" in question.text and (docs / "opis.md").exists()
    assert delete(client, "opis.md", confirmed="tak").status_code == 200 and (docs / "opis.md").exists()
    answer = delete(client, "opis.md", confirmed="1")
    assert answer.headers["location"] == f"{SCREEN}?ok=deleted&prosba=1"
    assert "Plik usunięty z serwera." in client.get(answer.headers["location"]).text
    delete(client, "podkatalog/stary.txt", confirmed="1")
    delete(client, "program.exe", confirmed="1")
    assert names(docs) == ["zostaje.md"]
    asked = [(r["kind"], r["args"]["names"]) for r in client.app.state.panel.requests()]
    assert asked == [("forget", ["program.exe"]), ("forget", ["podkatalog/stary.txt"]), ("forget", ["opis.md"])]


@pytest.mark.parametrize("name", ["../config.yaml", "..\\config.yaml", "/etc/passwd", "nie-ma.txt", "", ".", "podkatalog", ".ukryty.txt"])
def test_only_listed_files_can_be_deleted(client, docs, tmp_path, name):
    (docs / "podkatalog").mkdir()
    (docs / ".ukryty.txt").write_bytes(b"tekst")
    answer = delete(client, name, confirmed="1")
    assert answer.status_code == 404 and "Nie ma już takiego pliku." in answer.text
    assert (tmp_path / "config.yaml").exists() and names(docs) == [".ukryty.txt"] and client.app.state.panel.requests() == []


def test_a_file_in_use_stays_and_the_panel_says_so(client, docs, monkeypatch):
    def busy(self, missing_ok=False):
        raise PermissionError("plik otwarty w innym programie")

    (docs / "opis.md").write_bytes(b"tekst")
    token = page_csrf(client, SCREEN)
    with monkeypatch.context() as patch:
        patch.setattr(docfiles.Path, "unlink", busy)
        answer = client.post(f"{SCREEN}/usun", data={"csrf": token, "name": "opis.md", "confirmed": "1"})
    assert answer.status_code == 400 and "Serwer nie mógł usunąć pliku" in answer.text and "Nie usunięto:" in answer.text
    assert client.app.state.panel.requests() == []


def test_log_shows_who_changed_which_files(client, docs):
    (docs / "opis.md").write_bytes(b"stara")
    send(client, ("opis.md", b"nowa"), ("lista.txt", b"tekst"), ("program.exe", b"MZ"), replace="1")
    delete(client, "lista.txt", confirmed="1")
    uploaded, deleted = [e for e in reversed(client.app.state.panel.db.audit()) if e["action"].startswith("docs_")]
    assert (uploaded["login"], uploaded["details"]["saved"], uploaded["details"]["replaced"]) == ("admin", ["lista.txt"], ["opis.md"])
    assert deleted["details"] == {"deleted": ["lista.txt"]}
    page = client.get("/historia").text
    assert "wgranie plików" in page and "zapisane: lista.txt · zastąpione: opis.md · nie zapisano: program.exe" in page
    assert "usunięcie pliku" in page and "usunięte: lista.txt" in page
    client.get("/jezyk/en")
    english = client.get(f"{SCREEN}?wynik={uploaded['id']}").text
    assert "Upload result" in english and "program.exe: unsupported type" in english
    assert "Wynik wgrywania" not in client.get(f"{SCREEN}?wynik={deleted['id']}").text + client.get(f"{SCREEN}?wynik=999").text


@pytest.mark.parametrize("address, fields, screen", [
    (f"{SCREEN}/usun", {"name": "opis.md"}, SCREEN),  # pytanie o usunięcie bez JavaScriptu
    (f"{SCREEN}/usun", {"name": "nie-ma.md"}, SCREEN),
    ("/tryb/plan", {"plan_live_date": "jutro"}, "/tryb"),
    ("/harmonogram", {}, "/harmonogram"),
])
def test_language_switch_on_a_page_shown_after_a_form(client, docs, address, fields, screen):
    """Taka strona ma adres formularza, którego nie da się otworzyć: przełącznik prowadzi na jej ekran."""
    (docs / "opis.md").write_bytes(b"tekst")
    page = client.post(address, data={"csrf": page_csrf(client, screen), **fields})
    assert page.status_code != 303 and f'href="/jezyk/en?next={screen}"' in page.text
    assert client.get(client.get("/jezyk/en", params={"next": screen}).headers["location"]).status_code == 200


# --- stan plików i droga do odpowiedzi AI -----------------------------------------------------------


def test_each_file_shows_what_the_bot_knows_about_it(client, docs):
    st = client.app.state.panel
    files = {"nowy.md": "new", "zmieniony.md": "changed", "czeka.md": "waiting", "nieczytelny.pdf": "unreadable", "skan.pdf": "empty",
             "gotowy.md": "indexed", "umowa.docx": "skipped", "program.exe": "skipped"}
    for name in files:
        (docs / name).write_bytes(b"tekst")
    record = {name: {**docfiles_stamp(docs / name), "fragments": count}
              for name, count in (("zmieniony.md", 3), ("nieczytelny.pdf", None), ("skan.pdf", 0), ("gotowy.md", 4))}
    record["zmieniony.md"]["size"] += 1
    record["gotowy.md"]["mtime"] += 900  # dysk Windows zaokrągla czas zapisu
    st.bot_store.set_json(INDEXED_KEY, record)
    st.bot_store.set_json(APPROVED_KEY, [n for n in files if n != "nowy.md"])
    assert states(client) == files
    assert [f["state"] for f in st.documents(st.config()[0])["files"]] == list(files.values())  # najpierw to, co wymaga działania
    page = client.get(SCREEN).text
    for text in ("nowy, do zatwierdzenia", "nowa wersja, czeka na przebudowę", "4 fragm.", "nazwa zawiera „umow”", "nieobsługiwany typ"):
        assert text in page, text


def docfiles_stamp(path):
    stat = path.stat()
    return {"size": stat.st_size, "mtime": stat.st_mtime_ns}


def test_index_built_before_this_version_is_still_recognised(client, docs):
    st = client.app.state.panel
    for name in ("w indeksie.md", "bez fragmentow.md"):
        (docs / name).write_bytes(b"tekst")
    st.bot_store.set_json(APPROVED_KEY, ["w indeksie.md", "bez fragmentow.md"])
    index = Index(st.settings.index_db)
    index._db.execute("INSERT INTO chunks VALUES ('w indeksie.md', 'tekst', x'00000000')")
    index._db.commit()
    st.bot_store.set("ai_last_reindex", datetime.now(TZ).isoformat(timespec="seconds"))
    os.utime(docs / "w indeksie.md", (time.time() - 60,) * 2)
    assert states(client) == {"bez fragmentow.md": "waiting", "w indeksie.md": "indexed"}
    os.utime(docs / "w indeksie.md", (time.time() + 60,) * 2)  # zastąpiony już po tamtej przebudowie
    assert states(client)["w indeksie.md"] == "changed"


def ask_to_rebuild(client, **fields):
    """Przycisk na ekranie: przy zatwierdzaniu wysyła nazwy plików, które były w pytaniu."""
    form = {"kind": "reindex", "csrf": page_csrf(client, SCREEN), "next": SCREEN, **fields}
    assert client.post("/prosba", data=form).status_code == 303


@pytest.fixture
def bot(client, docs, plan, work, items):
    """Bot na tej samej bazie co panel: bot.answers() wykonuje czekające prośby i zwraca ostatnią."""
    st = client.app.state.panel
    watcher = ConfigWatcher(st.settings.config_file)
    service = Service(watcher.load(), plan, st.bot_store, work, items=items, now=fixed(TUESDAY))
    helper = Assistant(service, Index(st.settings.index_db), FakeLLM(), docs, min_score=0.5)

    def answers():
        async def main():
            recorder = RecordingBot(service, Actions(service, helper), assistant=helper)
            try:
                jobs = Jobs(recorder, st.settings.data)
                await PanelBridge(recorder, jobs, build_scheduler(jobs), watcher).process(limit=5)
            finally:
                await recorder.close()
        asyncio.run(main())
        return st.requests(1)[0]

    helper.answers = answers
    return helper


def test_from_upload_to_answer_and_out_of_the_index(client, bot):
    """Wgranie → zatwierdzenie → odpowiedź AI ze źródłem; usunięcie → bot zapomina plik bez przebudowy."""
    st, helper, bot_answers_requests = client.app.state.panel, bot, bot.answers
    send(client, ("moduly.docx", word_file("Detektor pogoda działa w katalogu.")), ("skan.pdf", minimal_pdf()), ("zepsuty.pdf", b"%PDF-1.7 brak reszty"))
    assert set(states(client).values()) == {"new"}
    ask_to_rebuild(client, approve="1", names=list(states(client)))
    assert bot_answers_requests()["status"] == "done"
    assert states(client) == {"zepsuty.pdf": "unreadable", "skan.pdf": "empty", "moduly.docx": "indexed"}
    assert "moduly.docx" in helper.ask("Bartek", "pogoda i detektor?")

    send(client, ("moduly.docx", word_file("Nowa treść o pogodzie i detektorach, dłuższa niż poprzednio.")), replace="1")
    assert states(client)["moduly.docx"] == "changed"
    page = client.get(SCREEN).text
    assert "Zatwierdź nowe i przebuduj" not in page  # nowa wersja znanego pliku nie wymaga zatwierdzania
    ask_to_rebuild(client)
    bot_answers_requests()
    assert states(client)["moduly.docx"] == "indexed"

    delete(client, "moduly.docx", confirmed="1")
    done = bot_answers_requests()
    assert done["status"] == "done" and "Usunięte z bazy wiedzy: moduly.docx. Fragmentów usuniętych z indeksu: 1." in done["result"]["text"]
    assert "moduly.docx" not in helper.ask("Bartek", "pogoda i detektor?")
    assert "moduly.docx" not in {**st.bot_store.get_json(INDEXED_KEY), **dict.fromkeys(st.bot_store.get_json(APPROVED_KEY))}
    send(client, ("moduly.docx", word_file()))  # wgrany ponownie znów czeka na zatwierdzenie
    assert states(client)["moduly.docx"] == "new"


def test_approval_covers_only_the_files_shown_in_the_question(client, bot):
    send(client, ("pierwszy.md", b"pogoda"))
    page = client.get(SCREEN).text  # ta strona zostaje otwarta, a w tym czasie ktoś wgrywa drugi plik
    assert page.count('name="names" value="pierwszy.md"') == 1
    send(client, ("drugi.md", b"pogoda"))
    ask_to_rebuild(client, approve="1", names=["pierwszy.md", "nie-ma-takiego.md"])
    assert "pierwszy.md" in bot.answers()["result"]["text"]
    assert states(client) == {"pierwszy.md": "indexed", "drugi.md": "new"}
    assert client.app.state.panel.bot_store.get_json(APPROVED_KEY) == ["pierwszy.md"]


def test_a_failed_rebuild_stays_visible_until_one_succeeds(client, bot, monkeypatch):
    def broken(*args):
        raise OllamaError("Ollama niedostępna (ConnectError)")

    send(client, ("opis.md", b"pogoda"))
    with monkeypatch.context() as patch:
        patch.setattr(bot.llm, "embed", broken, raising=False)
        ask_to_rebuild(client, approve="1", names=["opis.md"])
        done = bot.answers()
    assert done["status"] == "error" and "opis.md" in done["result"]["text"] and "ConnectError" in done["result"]["text"]
    assert "Ostatnia przebudowa się nie udała: Ollama niedostępna (ConnectError)" in client.get(SCREEN).text
    ask_to_rebuild(client)
    assert bot.answers()["status"] == "done"
    assert "nie udała" not in client.get(SCREEN).text and states(client) == {"opis.md": "indexed"}


def test_result_of_an_upload_says_what_is_true_now(client, bot):
    """Strona z wynikiem ma stały adres, więc „Wstecz” i odświeżenie pokazują ją także później."""
    answer = send(client, ("opis.md", b"pogoda"), follow=False).headers["location"]
    result = lambda: client.get(answer).text.split("data-upload-result")[1].split("</section>")[0]  # noqa: E731
    assert "gdy zatwierdzisz nowe pliki" in result() and "Zatwierdź nowe i przebuduj" in result()
    ask_to_rebuild(client, approve="1", names=["opis.md"])
    bot.answers()
    assert "Bot już z tego korzysta." in result() and "<button" not in result()

    answer = send(client, ("opis.md", b"nowa pogoda"), ("obcy.md", b"x"), replace="1", follow=False).headers["location"]
    assert "gdy zatwierdzisz nowe pliki" in result()
    answer = send(client, ("opis.md", b"jeszcze nowsza pogoda"), replace="1", follow=False).headers["location"]
    assert "po przebudowie indeksu" in result() and "Zatwierdź" not in result()  # obcy.md nie należy do tego wgrania
    delete(client, "opis.md", confirmed="1")
    assert "zastąpione" in result() and "Bot " not in result()


def test_a_name_added_to_the_skipped_ones_works_at_once(client, bot):
    send(client, ("Oferta pogoda.md", b"pogoda"))
    ask_to_rebuild(client, approve="1", names=["Oferta pogoda.md"])
    bot.answers()
    assert "Oferta pogoda.md" in bot.ask("Bartek", "pogoda?")
    path = client.app.state.panel.settings.config_file
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    data["ai"]["exclude_name_patterns"] = ["oferta"]
    path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    client.post("/prosba", data={"kind": "jira_test", "csrf": page_csrf(client), "next": "/"})
    bot.answers()  # każda prośba zaczyna od nowych ustawień, także ta, która nie dotyczy plików
    assert "Oferta pogoda.md" not in bot.ask("Bartek", "pogoda?")
    assert states(client) == {"Oferta pogoda.md": "skipped"}


# --- pliki, które miałyby zatrzymać bota --------------------------------------------------------------


def endless_sheet() -> bytes:
    """Arkusz (5 KB) z jednym wierszem o numerze 10^15: czytanie po kolei nigdy by się nie skończyło."""
    source, buffer = zipfile.ZipFile(io.BytesIO(sheet_file())), io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as target:
        for part in source.namelist():
            content = source.read(part)
            if part == "xl/worksheets/sheet1.xml":
                content = re.sub(rb"<dimension[^>]*/>", b"", content).replace(b'<row r="1"', b'<row r="1000000000000000"')
                assert b"1000000000000000" in content
            target.writestr(part, content)
    return buffer.getvalue()


def test_a_file_that_never_ends_does_not_stop_the_others(client, bot, docs, monkeypatch):
    monkeypatch.setattr("app.ai.assistant.read_document", lambda path: read_document(path, seconds=4))
    send(client, ("bez konca.xlsx", endless_sheet()), ("dobry.docx", word_file("Pogoda i detektor.")))
    ask_to_rebuild(client, approve="1", names=list(states(client)))
    started = time.monotonic()
    assert bot.answers()["status"] == "done"
    assert time.monotonic() - started < 20
    assert states(client) == {"bez konca.xlsx": "unreadable", "dobry.docx": "indexed"}
    assert "plik uszkodzony, z hasłem albo zbyt duży" in client.get(SCREEN).text


def test_documents_are_read_apart_from_the_bot(tmp_path, monkeypatch):
    for name, content in (("a.docx", word_file("Zażółć")), ("b.xlsx", sheet_file()), ("c.txt", "Zażółć".encode("cp1250"))):
        (tmp_path / name).write_bytes(content)
    assert [read_document(tmp_path / n) for n in ("a.docx", "b.xlsx", "c.txt")] == ["Zażółć", "Arkusz: Sheet\nZakres", "Zażółć"]
    (tmp_path / "zepsuty.docx").write_bytes(b"PK to nie jest archiwum")
    with pytest.raises(Unreadable, match="PackageNotFoundError"):
        read_document(tmp_path / "zepsuty.docx")
    monkeypatch.setattr("app.ai.reader.TEXT_LIMIT", 3)
    with pytest.raises(Unreadable, match="tekst ponad limit"):
        read_document(tmp_path / "c.txt")

    seen = {}
    monkeypatch.setenv("JIRA_TOKEN", "tajny")
    monkeypatch.setattr("app.ai.reader.subprocess.run", lambda *a, **k: seen.update(k["env"]) or type("P", (), {"returncode": 0, "stdout": b"ok"}))
    assert read_document(tmp_path / "a.docx") == "ok"
    assert "JIRA_TOKEN" not in seen and seen  # program czytający cudze pliki nie dostaje tokenów


def minimal_pdf():
    from pypdf import PdfWriter

    buffer = io.BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    writer.write(buffer)
    return buffer.getvalue()


def test_bot_forgets_deleted_files_with_ai_off(tmp_path, plan, work, items):
    from test_bridge import harness

    index = Index(tmp_path / "ai_index.db")
    index._db.execute("INSERT INTO chunks VALUES ('a.md', 'a', x'00'), ('a.md', 'b', x'00'), ('b.md', 'c', x'00')")
    index._db.commit()

    async def check(h):
        store = h.bot.service.store
        store.set_json(APPROVED_KEY, ["a.md", "b.md"])
        store.add_panel_request("forget", {"names": ["a.md"]}, "admin", fixed(TUESDAY)())
        await h.bridge.process()
        return store.get_json(APPROVED_KEY), store.get_json(INDEXED_KEY)

    service, (approved, record) = harness(tmp_path, plan, work, items, coroutine=check)
    assert approved == ["b.md"] and record is None  # brak zapisu przebudowy zostaje: panel czyta wtedy sam indeks
    with sqlite3.connect(tmp_path / "ai_index.db") as db:
        assert db.execute("SELECT ref FROM chunks").fetchall() == [("b.md",)]


@pytest.mark.parametrize("raw", ["Zażółć gęślą jaźń".encode(code) for code in ("utf-8", "utf-8-sig", "cp1250", "utf-16")],
                         ids=["utf-8", "utf-8 z BOM", "windows-1250", "utf-16"])
def test_polish_letters_in_text_files(tmp_path, raw):
    path = tmp_path / "tekst.txt"
    path.write_bytes(raw)
    assert read_plain(path) == "Zażółć gęślą jaźń"
