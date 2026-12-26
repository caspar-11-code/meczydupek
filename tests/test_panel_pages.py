"""Panel administratora oczami przeglądarki: formularz zapisany bez zmian niczego nie zmienia, każde pole, przycisk
i odnośnik ma nazwę dla czytnika ekranu, a obca treść wpisana w dowolne pole nigdy nie staje się kodem strony."""

import re

from html.parser import HTMLParser
from itertools import pairwise

import pytest

from app.config import parse_config
from app.panel.common import NAV_LINKS
from app.store import Store

from panel_helpers import logged_in, make_client, panel_config, some_docs

VOID = {"input", "br", "img", "meta", "link", "hr", "source", "use", "path"}


class Page(HTMLParser):
    """Zbiera to, co zebrałaby przeglądarka: pola formularzy (niezaznaczone pole wyboru nie jest wysyłane), nazwy, nagłówki."""

    def __init__(self, html: str):
        super().__init__()
        self.forms, self.headings, self.unnamed = [], [], []
        self.stack, self.select, self.option, self.labels_for, self.waiting = [], None, None, set(), []
        self.feed(html)
        self.unnamed += [what for ident, what in self.waiting if ident not in self.labels_for]

    def _add(self, name, value):
        if self.forms and name and any(tag == "form" for tag, _, _ in self.stack):
            self.forms[-1]["fields"].append((name, value))

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "form":
            self.forms.append({"action": a.get("action", ""), "method": a.get("method", "get").lower(), "fields": []})
        if tag == "label" and a.get("for"):
            self.labels_for.add(a["for"])
        if tag[0] == "h" and tag[1:].isdigit():
            self.headings.append(int(tag[1:]))
        if tag in ("input", "select", "textarea") and a.get("type") != "hidden" and "hidden" not in a:
            inside = any(t == "label" for t, _, _ in self.stack)
            if not (inside or a.get("aria-label") or a.get("aria-labelledby") or a.get("type") == "submit"):
                self.waiting.append((a.get("id"), f"{tag} {a.get('name')}"))
        if tag == "input" and "disabled" not in a:
            kind = a.get("type", "text")
            if kind not in ("checkbox", "radio") or "checked" in a:
                self._add(a.get("name"), a.get("value", "on" if kind in ("checkbox", "radio") else ""))
        elif tag == "select":
            self.select = {"name": a.get("name"), "first": None, "chosen": None}
        elif tag == "option" and self.select is not None:
            value = a.get("value", "")
            self.select["first"] = value if self.select["first"] is None else self.select["first"]
            if "selected" in a:
                self.select["chosen"] = value
        if tag not in VOID:
            self.stack.append((tag, a, []))

    def handle_startendtag(self, tag, attrs):
        if tag in VOID:
            self.handle_starttag(tag, attrs)

    def handle_data(self, data):
        for _, _, text in self.stack:
            text.append(data)

    def handle_endtag(self, tag):
        while self.stack:
            open_tag, a, text = self.stack.pop()
            words = "".join(text).strip()
            if open_tag == "select" and self.select is not None:
                chosen = self.select["chosen"] if self.select["chosen"] is not None else self.select["first"]
                self._add(self.select["name"], chosen or "")
                self.select = None
            if open_tag == "textarea":
                self._add(a.get("name"), "".join(text).removeprefix("\n"))
            if open_tag in ("a", "button") and not (words or a.get("aria-label") or a.get("title")):
                self.unnamed.append(f"{open_tag} {a.get('class')}")
            # napis w nagłówku strony znika na telefonie, więc odnośnik z ikoną musi mieć nazwę zapisaną osobno
            if open_tag == "a" and a.get("class") in ("top-link", "brand") and not a.get("aria-label"):
                self.unnamed.append(f"a {a.get('class')} bez aria-label")
            if open_tag == tag:
                break


def screens(client):
    return [path for path, _ in NAV_LINKS if client.get(path).status_code == 200]


def as_browser(client, path, action):
    """Formularz ze strony wysłany tak, jak zrobiłaby to przeglądarka po samym kliknięciu „Zapisz”."""
    form = next(f for f in Page(client.get(path).text).forms if f["action"] == action and "wersja" in dict(f["fields"]))
    body: dict[str, list[str]] = {}
    for name, value in form["fields"]:
        body.setdefault(name, []).append(value)
    return client.post(action, data=body)


SWITCHES = {
    "spotkanie": {"team_meeting": "TUE 17:00", "daily_digest": "", "weekly_overview": ""},
    "codziennie": {"team_meeting": "", "daily_digest": "09:00", "weekly_overview": "MON 08:30"},
}


@pytest.mark.parametrize("switches", list(SWITCHES))
def test_forms_saved_unchanged_keep_every_setting(tmp_path, switches):
    data = panel_config()
    data["schedule"] = {"working_hours": "08:00-18:00", "weekly_summary": "FRI 14:00", **SWITCHES[switches]}
    client, _, settings = logged_in(tmp_path, data)
    before = parse_config(settings.config_file.read_text(encoding="utf-8"))
    pages = [("/tryb", "/tryb/jezyk")] + [(p, p) for p in ("/harmonogram", "/przypomnienia", "/osoby", "/ai", "/jira", "/wyglad")]
    for path, action in pages:
        first = as_browser(client, path, action)  # może dopisać do pliku wartości domyślne, ale nic nie zmienia
        assert first.status_code == 303 and "ok=" in first.headers["location"], action
        assert parse_config(settings.config_file.read_text(encoding="utf-8")) == before, action
        assert as_browser(client, path, action).headers["location"].endswith("ok=none"), action


def test_every_field_link_and_button_has_a_name(tmp_path):
    client, _, _ = logged_in(tmp_path, docs=some_docs(tmp_path))
    for code in ("pl", "en"):
        client.get(f"/jezyk/{code}")
        for path in screens(client):
            page = Page(client.get(path).text)
            assert page.unnamed == [], (code, path)
            assert page.headings.count(1) == 1, path
            assert all(b <= a + 1 for a, b in pairwise(page.headings)), (path, page.headings)


HOSTILE = "\"'><x-obcy></x-obcy><script>1</script>{{7*7}}\x07"


def test_hostile_text_in_any_field_never_becomes_code(tmp_path):
    """Każde pole każdego formularza po kolei: żadnego błędu serwera, żadnego kodu na ekranach, plik ustawień zawsze poprawny."""
    client, _, settings = logged_in(tmp_path, docs=some_docs(tmp_path))
    client.app.state.panel.ollama = lambda cfg: {"available": True, "models": [cfg.ai.llm_model], "loaded": []}  # bez czekania na sieć
    good, paths, seen = settings.config_file.read_bytes(), screens(client), set()
    for path in paths:
        for form in Page(client.get(path).text).forms:
            for name in dict(form["fields"]):
                kind = (form["action"], re.sub(r"\d+", "#", name))  # w tabeli osób wystarczy jeden wiersz
                if form["method"] != "post" or form["action"] == "/wyloguj" or name in ("csrf", "wersja") or kind in seen:
                    continue
                seen.add(kind)
                settings.config_file.write_bytes(good)  # ta sama wersja pliku, więc formularz z początku nadal jest aktualny
                answer = client.post(form["action"], data={**dict(form["fields"]), name: HOSTILE})
                assert answer.status_code in (200, 303, 400, 403, 404), kind
                assert "<x-obcy" not in answer.text, kind
                assert answer.status_code != 303 or "<x-obcy" not in client.get(path).text, kind  # także po zapisaniu
                parse_config(settings.config_file.read_text(encoding="utf-8"))  # nadal da się wczytać
            assert [p for p in paths if "<x-obcy" in client.get(p).text] == [], form["action"]
            settings.config_file.write_bytes(good)
    assert len(seen) > 40


def test_long_request_result_can_be_read_in_full(tmp_path):
    """Przegląd, „Ostatnie prośby do bota”: skrócony wynik ma obok całą treść (okienko po najechaniu), krótki jest po prostu tekstem."""
    client, _, settings = logged_in(tmp_path)
    long = "29/12/2026 → kanał\n" + "\n".join(f"- Punkt {n} z **briefu** <b>x</b>" for n in range(1, 15)) + "\nKoniec wyniku."
    store = Store(settings.bot_db)
    for text in (long, "Odczytano elementów: 184"):
        number = store.add_panel_request("sync", {}, "admin", settings.clock())
        store.finish_panel_request(number, "done", {"text": text}, settings.clock())
    store.close()
    page = client.get("/").text
    assert page.count('<details class="peek">') == 1
    summary, box = re.search(r'<details class="peek"><summary>(.*?)</summary><div class="peek-box"[^>]*>(.*?)</div></details>', page, re.S).groups()
    assert len(summary) < 130 and summary.endswith("...") and "Koniec" not in summary
    assert box.startswith("29/12/2026 → kanał\n- Punkt 1 z briefu &lt;b&gt;x&lt;/b&gt;\n") and box.endswith("Koniec wyniku.")
    assert 'tabindex="0"' in page and '<td class="clip">Odczytano elementów: 184</td>' in page


def test_login_page_has_names_too(tmp_path):
    client, _, _ = make_client(tmp_path)
    page = Page(client.get("/logowanie").text)
    assert page.unnamed == [] and page.headings == [1]
