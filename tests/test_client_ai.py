import json
from datetime import date

import httpx
import pytest

from app.ai.assistant import NOT_FOUND, SUFFIX, Assistant
from app.ai.documents import chunk_text, list_documents
from app.ai.index import Index
from app.content_filter import REFUSAL
from app.jira_client import JiraAuthError, JiraClient, JiraError

from conftest import by_id


def client(handler, sleeps=None):
    return JiraClient("https://api.example/ex/jira/c1", "tajny-token", transport=httpx.MockTransport(handler),
                      sleep=(sleeps.append if sleeps is not None else lambda _: None))


def test_search_pagination():
    def handler(request):
        assert request.headers["Authorization"] == "Bearer tajny-token"
        assert request.url.path == "/ex/jira/c1/rest/api/3/search/jql"
        body = httpx.Response(200, content=request.content).json()
        if "nextPageToken" not in body:
            return httpx.Response(200, json={"issues": [{"key": "A-1"}], "nextPageToken": "t", "isLast": False})
        return httpx.Response(200, json={"issues": [{"key": "A-2"}], "isLast": True})

    assert [i["key"] for i in client(handler).search("project = A", ["summary"])] == ["A-1", "A-2"]


def test_rate_limit_retry_for_post():
    attempts, sleeps = [], []

    def handler(request):
        attempts.append(1)
        if len(attempts) == 1:
            return httpx.Response(429, headers={"Retry-After": "7"})
        return httpx.Response(201, json={"key": "A-3"})

    assert client(handler, sleeps).create_issue({})["key"] == "A-3"
    assert sleeps == [7.0]


def test_post_not_repeated_on_server_error():
    attempts = []

    def handler(request):
        attempts.append(1)
        return httpx.Response(502)

    with pytest.raises(JiraError):
        client(handler).create_issue({})
    assert len(attempts) == 1


def test_auth_error_without_token_in_message():
    def handler(request):
        return httpx.Response(401, json={"errorMessages": ["Unauthorized"]})

    with pytest.raises(JiraAuthError) as error:
        client(handler).myself()
    assert "tajny-token" not in str(error.value)


def test_bulk_edit_without_notifications():
    seen = []

    def handler(request):
        seen.append(request.url.params.get("notifyUsers"))
        return httpx.Response(204)

    client(handler).edit_issue("A-1", fields={"duedate": "2027-01-31"}, notify=False)
    client(handler).edit_issue("A-1", fields={"duedate": "2027-01-31"})
    assert seen == ["false", None]


def test_errors_are_readable():
    def handler(request):
        return httpx.Response(400, json={"errors": {"duedate": "zły format"}})

    with pytest.raises(JiraError, match="duedate"):
        client(handler).edit_issue("A-1", fields={"duedate": "x"})


# --- AI --------------------------------------------------------------------------

class FakeLLM:
    def __init__(self, answer="R7 prowadzi Bartek."):
        self.answer = answer
        self.chats = 0

    def embed(self, model, texts):
        words = ["r7", "bartek", "wsl2", "detektor", "katalog", "pogoda"]
        # tekst bez żadnego z tych słów = wektor zerowy (nic do niego nie jest „podobne”)
        return [[float(w in t.lower()) for w in words] for t in texts]

    def chat(self, model, system, user, **kwargs):
        self.chats += 1
        return self.answer


def test_documents_exclusion(tmp_path):
    for name in ("Opis systemu.md", "Budżet projektu.xlsx", "Umowa.docx", "notatki.txt", "obraz.png", "stawki.pdf"):
        (tmp_path / name).write_text("x", encoding="utf-8")
    included, skipped = list_documents(tmp_path, ["budżet", "umow", "stawk"])
    assert sorted(p.name for p in included) == ["Opis systemu.md", "notatki.txt"]
    assert sorted(p.name for p, _ in skipped) == ["Budżet projektu.xlsx", "Umowa.docx", "obraz.png", "stawki.pdf"]


def test_chunks():
    text = "\n\n".join(f"Akapit {i}. " + "słowo " * 40 for i in range(20))
    chunks = chunk_text(text, size=1000, overlap=150)
    assert len(chunks) > 3 and all(len(c) <= 1000 for c in chunks)
    assert chunks[0].startswith("Akapit 0")


def assistant(service, tmp_path, llm):
    docs = tmp_path / "docs"
    docs.mkdir(exist_ok=True)
    (docs / "opis.md").write_text("Detektor tekstu usuwamy.\nStawka 100 zł.", encoding="utf-8")
    helper = Assistant(service, Index(tmp_path / "i.db"), llm, docs, min_score=0.5)
    helper.approve_documents()
    helper.reindex()
    return helper


def test_obsolete_status_reaches_the_index(service, tmp_path):
    """AI ma wiedzieć, że sprawa jest nieaktualna, a nie „Gotowe”."""
    item = next(i for i in service.items.values() if i.plan_id == "R1-02")
    item.status, item.labels = "done", [*item.labels, "nieaktualne"]
    helper = Assistant(service, Index(tmp_path / "i4.db"), FakeLLM(), tmp_path / "puste", min_score=0.5)
    text = next(f.text for f in helper.jira_fragments() if f.ref == item.ref)
    assert "Status: Nieaktualne." in text


def test_assistant_answers_with_sources(service, tmp_path):
    llm = FakeLLM()
    helper = assistant(service, tmp_path, llm)
    answer = helper.ask("Bartek", "Kto prowadzi R7?")
    assert "Źródła:" in answer and SUFFIX in answer
    assert len(answer) <= 1200


def test_assistant_refuses_money_without_model(service, tmp_path):
    llm = FakeLLM()
    helper = assistant(service, tmp_path, llm)
    assert helper.ask("Bartek", "Jakie są stawki?") == REFUSAL
    assert llm.chats == 0


def test_assistant_not_found_and_filtered_answer(service, tmp_path):
    llm = FakeLLM("To kosztuje 100 zł.")
    helper = assistant(service, tmp_path, llm)
    assert helper.ask("Bartek", "xyz qwerty") == NOT_FOUND
    assert helper.ask("Bartek", "Kto prowadzi R7?") == REFUSAL


def test_unapproved_documents_are_not_indexed(service, tmp_path):
    helper = Assistant(service, Index(tmp_path / "i2.db"), FakeLLM(), tmp_path / "puste", min_score=0.5)
    (tmp_path / "puste").mkdir()
    (tmp_path / "puste" / "nowy.md").write_text("tajne wsl2", encoding="utf-8")
    message = helper.reindex()
    assert "czekających na akceptację: 1" in message


def test_new_documents_listed_and_approved(service, tmp_path):
    docs = tmp_path / "dok"
    docs.mkdir()
    (docs / "stary.md").write_text("R7 prowadzi Bartek.", encoding="utf-8")
    helper = Assistant(service, Index(tmp_path / "i3.db"), FakeLLM(), docs, min_score=0.5)
    assert helper.approve_documents() == ["stary.md"]
    (docs / "nowy.md").write_text("WSL2 na serwerze.", encoding="utf-8")
    (docs / "Umowa ramowa.docx").write_text("x", encoding="utf-8")
    assert "nowy.md  ← nowy" in helper.documents_text() and "stary.md  ← nowy" not in helper.documents_text()

    shown = helper.reindex()  # /mdk-reindeks: nowego pliku jeszcze nie ma w indeksie
    assert "czekających na akceptację: 1\n• nowy.md\nZatwierdzenie: /mdk-reindeks nowe:zatwierdz" in shown
    assert "Pominięte (1):\n• Umowa ramowa.docx – nazwa zawiera „umow”" in shown
    assert not any(f.ref == "nowy.md" for _, f in helper.index.search([0, 0, 1, 0, 0, 0]))

    approved = helper.approve_and_reindex()  # /mdk-reindeks nowe:zatwierdz
    assert approved.startswith("Zatwierdzone nowe dokumenty (1):\n• nowy.md\nIndeks gotowy:")
    assert "czekających" not in approved
    assert any(f.ref == "nowy.md" for _, f in helper.index.search([0, 0, 1, 0, 0, 0]))
    assert helper.approve_and_reindex().startswith("Nowych dokumentów do zatwierdzenia nie było.")


def test_long_file_lists_are_shortened():
    from app.ai.assistant import bullets

    lines = bullets([f"plik{i}.md" for i in range(20)], limit=15)
    assert len(lines) == 16 and lines[-1] == "• … i jeszcze 5"


def test_question_limit(service, tmp_path):
    helper = assistant(service, tmp_path, FakeLLM())
    service.cfg.ai.questions_per_user_per_day = 1
    helper.ask("Michał", "Kto prowadzi R7?")
    assert "Limit" in helper.ask("Michał", "Kto prowadzi R7?")


def test_suggest(service, tmp_path):
    helper = assistant(service, tmp_path, FakeLLM("1) Spisać karty."))
    service._now = lambda: __import__("datetime").datetime(2026, 12, 1, 10)
    text = helper.suggest("Michał", by_id(service.items, "R1-01"))
    assert text.startswith("Sugestie")
    assert date(2026, 12, 1) == service.today()


# --- szybsze odpowiedzi AI (0.2.3) ---------------------------------------------

class StreamingLLM(FakeLLM):
    def __init__(self, answer="R7 prowadzi Bartek.", loaded=False):
        super().__init__(answer)
        self.loaded = loaded

    def is_loaded(self, model):
        return self.loaded

    def chat_stream(self, model, system, user, **kwargs):
        self.chats += 1
        for word in self.answer.split(" "):
            yield word + " "


def test_assistant_streams_and_announces_loading(service, tmp_path, monkeypatch):
    import app.ai.assistant as module

    monkeypatch.setattr(module, "PROGRESS_EVERY", 0)
    llm = StreamingLLM("R7 prowadzi Bartek, a wsparcie daje Tomek.")
    helper = assistant(service, tmp_path, llm)
    seen = []
    answer = helper.ask("Bartek", "Kto prowadzi R7?", seen.append)
    assert seen[0].startswith("⏳ Model AI uruchamia się") and "Po 20 minutach bez pytań" in seen[0]
    assert seen[1].endswith("▌") and seen[-1].startswith("R7 prowadzi Bartek, a wsparcie")
    assert answer.startswith("R7 prowadzi Bartek, a wsparcie daje Tomek.") and "Źródła:" in answer

    llm.loaded, seen = True, []
    helper.ask("Bartek", "Kto prowadzi R7?", seen.append)
    assert not any(text.startswith("⏳") for text in seen)  # model już w pamięci – bez komunikatu


def test_streamed_forbidden_text_is_never_shown(service, tmp_path, monkeypatch):
    import app.ai.assistant as module

    monkeypatch.setattr(module, "PROGRESS_EVERY", 0)
    helper = assistant(service, tmp_path, StreamingLLM("R7 kosztuje 100 zł i tyle.", loaded=True))
    seen = []
    assert helper.ask("Bartek", "Kto prowadzi R7?", seen.append) == REFUSAL
    assert all("zł" not in text for text in seen)


def test_ollama_stream_and_loaded_models():
    from app.ai.ollama import OllamaClient

    bodies = []

    def handler(request):
        if request.url.path == "/api/ps":
            return httpx.Response(200, json={"models": [{"name": "bge-m3:latest", "model": "bge-m3:latest"}]})
        bodies.append(request.read())
        lines = [
            '{"message": {"content": "Dzień "}, "done": false}',
            '{"message": {"content": "dobry"}, "done": false}',
            '{"message": {"content": ""}, "done": true}',
        ]
        return httpx.Response(200, content="\n".join(lines).encode())

    llm = OllamaClient("http://ollama", transport=httpx.MockTransport(handler), keep_alive="20m")
    assert "".join(llm.chat_stream("bielik", "s", "u")) == "Dzień dobry"
    assert b'"keep_alive":"20m"' in bodies[0].replace(b" ", b"") and b'"stream":true' in bodies[0].replace(b" ", b"")
    assert llm.is_loaded("bge-m3:latest") and not llm.is_loaded("bielik")


def test_missing_vectors_are_an_error_not_a_shorter_index():
    """Model oddał mniej wektorów niż tekstów: przebudowa się nie udaje i zostaje poprzedni indeks, zamiast po cichu gubić dokumenty."""
    from app.ai.ollama import OllamaClient, OllamaError

    def handler(request):
        texts = json.loads(request.read())["input"]
        return httpx.Response(200, json={"embeddings": [[1.0]] * (len(texts) - (len(texts) < 32))})

    llm = OllamaClient("http://ollama", transport=httpx.MockTransport(handler))
    assert len(llm.embed("bge-m3", ["tekst"] * 64)) == 64
    with pytest.raises(OllamaError):
        llm.embed("bge-m3", ["tekst"] * 40)  # druga porcja (8 tekstów) wraca niepełna
