"""Wspólne dla testów panelu: aplikacja na plikach w tmp_path, zegar, logowanie."""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import yaml
from fastapi.testclient import TestClient

from app.panel import konto
from app.panel.settings import PanelSettings
from app.panel.web import create_app

from conftest import config_dict

TZ = ZoneInfo("Europe/Warsaw")
PASSWORD = "bardzo-dlugie-haslo-testowe"


class Clock:
    def __init__(self, when: datetime | None = None):
        self.when = when or datetime(2026, 12, 1, 10, 0, tzinfo=TZ)

    def __call__(self) -> datetime:
        return self.when

    def advance(self, **delta) -> None:
        self.when += timedelta(**delta)


def panel_config() -> dict:
    data = config_dict()
    data["ai"] = {"ollama_url": "http://127.0.0.1:9"}  # zamknięty port – bez czekania na DNS w testach
    return data


def write_config(path, data=None) -> None:
    text = yaml.safe_dump(data or panel_config(), allow_unicode=True, sort_keys=False)
    path.write_text("# Konfiguracja testowa – komentarz musi przetrwać zapis z panelu.\n" + text, encoding="utf-8")


def make_client(tmp_path, data=None, docs=None, **extra) -> tuple[TestClient, Clock, PanelSettings]:
    config_file = tmp_path / "config.yaml"
    if not config_file.exists():
        write_config(config_file, data)
    clock = Clock()
    settings = PanelSettings(
        config_file=config_file, data=tmp_path / "data", allowed_hosts=("testserver",), clock=clock,
        docs_path=docs, **extra,
    )
    app = create_app(settings)
    konto.main(["dodaj", "admin"], db=app.state.panel.db, password=PASSWORD)
    return TestClient(app, follow_redirects=False), clock, settings


def some_docs(tmp_path):
    """Katalog dokumentów z plikiem nowym, z nieobsługiwanym i w podkatalogu: ekran Baza wiedzy ma wtedy wszystkie formularze."""
    folder = tmp_path / "dokumenty"
    (folder / "podkatalog").mkdir(parents=True)
    for name in ("notatki.md", "program.exe", "podkatalog/lista.txt"):
        (folder / name).write_text("tekst", encoding="utf-8")
    return folder


def csrf_of(html: str) -> str:
    return re.search(r'name="csrf" value="([^"]+)"', html).group(1)


def login(client: TestClient, user: str = "admin", password: str = PASSWORD):
    page = client.get("/logowanie")
    return client.post("/logowanie", data={"login": user, "password": password, "csrf": csrf_of(page.text)})


def logged_in(tmp_path, data=None, docs=None):
    client, clock, settings = make_client(tmp_path, data, docs)
    assert login(client).status_code == 303
    return client, clock, settings


def page_csrf(client: TestClient, path: str = "/") -> str:
    return csrf_of(client.get(path).text)
