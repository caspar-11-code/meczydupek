"""Obchód działającego panelu po wdrożeniu: logowanie, każdy ekran i odnośnik (PL i EN), każdy formularz zapisany bez zmian.

Sama strona logowania nie wystarcza: 25/12/2026 działała, a zaraz po zalogowaniu był błąd 500. Skrypt czyta te same pliki
i zmienne co panel, ale pracuje na kopii w katalogu tymczasowym; konto próbne istnieje tylko w tej kopii.
W systemie bota: sh -c "docker exec -i meczydupek-panel python - < scripts/obchod_panelu.py"   (na końcu ma być „błędy: 0”)
"""

import re
import secrets
import shutil
import sqlite3
import sys
import tempfile
import warnings
from html import unescape
from html.parser import HTMLParser
from pathlib import Path

warnings.filterwarnings("ignore")
sys.path.insert(0, "/app" if Path("/app/app").exists() else ".")

from fastapi.testclient import TestClient  # noqa: E402

from app import __version__  # noqa: E402
from app.config import parse_config  # noqa: E402
from app.panel import konto  # noqa: E402
from app.panel.common import NAV_LINKS  # noqa: E402
from app.panel.settings import PanelSettings  # noqa: E402
from app.panel.web import create_app  # noqa: E402


class Forms(HTMLParser):
    """Formularze strony z tym, co wysłałaby przeglądarka, gdyby nikt nie dotknął pól."""

    def __init__(self, html: str):
        super().__init__()
        self.forms, self.fields, self.select, self.area = [], None, None, None
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "form":
            self.fields = {}
            self.forms.append((a.get("action", ""), a.get("method", "get").lower(), self.fields))
        elif self.fields is None or "disabled" in a:
            return
        elif tag == "input" and a.get("name") and (a.get("type") not in ("checkbox", "radio") or "checked" in a):
            self.fields.setdefault(a["name"], []).append(a.get("value", "on" if a.get("type") in ("checkbox", "radio") else ""))
        elif tag == "select":
            self.select = [a.get("name"), None, None]
        elif tag == "option" and self.select:
            value = a.get("value", "")
            self.select[1] = value if self.select[1] is None else self.select[1]
            self.select[2] = value if "selected" in a else self.select[2]
        elif tag == "textarea":
            self.area = [a.get("name"), ""]

    def handle_data(self, data):
        if self.area:
            self.area[1] += data

    def handle_endtag(self, tag):
        if tag == "form":
            self.fields = None
        elif tag == "select" and self.select:
            name, first, chosen = self.select
            self.fields.setdefault(name, []).append((chosen if chosen is not None else first) or "")
            self.select = None
        elif tag == "textarea" and self.area:
            self.fields.setdefault(self.area[0], []).append(self.area[1].removeprefix("\n"))
            self.area = None


def main() -> int:
    st = PanelSettings.from_env()
    copy = Path(tempfile.mkdtemp())
    errors = []
    try:
        for name in ("meczydupek", "ai_index"):
            if (st.data / f"{name}.db").exists():
                source = sqlite3.connect((st.data / f"{name}.db").resolve().as_uri() + "?mode=ro", uri=True)
                target = sqlite3.connect(copy / f"{name}.db")
                source.backup(target)
                target.close()
                source.close()
        if (st.data / "plan_seed.json").exists():
            shutil.copy(st.data / "plan_seed.json", copy)
        shutil.copy(st.config_file, copy / "config.yaml")
        host = st.allowed_hosts[-1]  # adres dodatkowy (np. ZeroTier), gdy jest ustawiony
        st.data, st.config_file = copy, copy / "config.yaml"
        app, password = create_app(st), secrets.token_urlsafe(18)
        konto.main(["dodaj", "proba"], db=app.state.panel.db, password=password)
        client = TestClient(app, base_url=f"http://{host if host != '::1' else 'localhost'}:{st.port}",
                            follow_redirects=False, raise_server_exceptions=False)
        _, _, fields = Forms(client.get("/logowanie").text).forms[0]
        if client.post("/logowanie", data={**fields, "login": "proba", "password": password}).headers.get("location") != "/":
            errors.append("logowanie")

        opened, forms = 0, {}
        for language in ("en", "pl"):
            client.get(f"/jezyk/{language}")
            queue = [path for path, _ in NAV_LINKS]  # całe menu, także gdy pierwszy ekran nie działa
            known = set(queue)
            while queue:
                path = queue.pop(0)
                page = client.get(path)
                opened += 1
                if page.status_code not in (200, 303):
                    errors.append(f"{path} → {page.status_code}")
                if "text/html" not in page.headers.get("content-type", ""):
                    continue
                if "?" not in path:
                    forms.update({f[0]: path for f in Forms(page.text).forms if f[1] == "post"})
                for link in (unescape(h).split("#")[0] for h in re.findall(r'href="([^"]+)"', page.text)):
                    if link.startswith("/") and not link.startswith(("/static/", "/jezyk/")) and link not in known:
                        known.add(link)
                        queue.append(link)

        before, saved = parse_config(st.config_file.read_text(encoding="utf-8")), 0
        for action, path in forms.items():
            fields = next((f[2] for f in Forms(client.get(path).text).forms if f[0] == action), None)
            if fields is None or "password" in fields or action in ("/wyloguj", "/tryb/plan") or action.startswith("/zadania"):
                continue  # wylogowanie, data startu, zmiany potwierdzane hasłem i działania na zadaniach: poza obchodem
            answer, saved = client.post(action, data=fields).status_code, saved + 1
            if answer != 303 or parse_config(st.config_file.read_text(encoding="utf-8")) != before:
                errors.append(f"zapis {action} → {answer}, ustawienia te same: "
                              f"{parse_config(st.config_file.read_text(encoding='utf-8')) == before}")
        print(f"Panel {__version__}: otwartych stron {opened}, zapisanych formularzy {saved}, błędy: {len(errors)}")
        for line in errors:
            print("  BŁĄD", line)
    finally:
        shutil.rmtree(copy, ignore_errors=True)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
