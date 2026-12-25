"""Panel w warunkach serwera: ten sam plan co bot, pusty albo uszkodzony plik planu, dodatkowy adres (MDK_PANEL_HOSTS)."""

from pathlib import Path

import pytest
import yaml

import scripts.obchod_panelu as obchod_panelu
from app.panel.common import NAV_LINKS
from app.panel.settings import LOCAL_HOSTS, PanelSettings
from app.panel.state import PanelState

from panel_helpers import logged_in, make_client, some_docs, write_config

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("content", [b"", b"{", b"[]", None], ids=["pusty", "urwany", "lista", "brak"])
def test_screens_open_without_a_usable_plan(tmp_path, content):
    """25/12/2026 na serwerze: panel widział pusty plan_seed.json i po zalogowaniu był tylko „Internal Server Error”."""
    (tmp_path / "data").mkdir()
    if content is not None:
        (tmp_path / "data" / "plan_seed.json").write_bytes(content)
    client, _, _ = logged_in(tmp_path)
    assert {path: client.get(path).status_code for path, _ in NAV_LINKS} == {path: 200 for path, _ in NAV_LINKS}
    if (ROOT / "data" / "plan_seed.json").exists():
        assert client.app.state.panel.plan().tasks  # kopia planu z obrazu


class Compose(yaml.SafeLoader):
    pass


Compose.add_constructor("!reset", lambda loader, node: None)


def test_server_settings_give_the_panel_the_same_data_as_the_bot():
    text = (ROOT / "deploy" / "docker-compose.override.wsl.yml").read_text(encoding="utf-8")
    services = yaml.load(text, Loader=Compose)["services"]
    data = {name: sorted(v.removesuffix(":ro") for v in services[name]["volumes"] if ":/app/data" in v) for name in ("bot", "panel")}
    assert data["bot"] == data["panel"] and len(data["bot"]) == 2


def test_only_the_panel_can_change_documents():
    services = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))["services"]
    docs = {name: next(v for v in services[name]["volumes"] if ":/docs" in v) for name in ("bot", "panel")}
    assert docs["bot"] == docs["panel"] + ":ro" and docs["panel"].endswith(":/docs")


def test_extra_address_is_accepted_and_the_sign_in_text_fits(tmp_path, monkeypatch):
    monkeypatch.delenv("MDK_PANEL_HOSTS", raising=False)
    assert PanelSettings.from_env().remote is False
    monkeypatch.setenv("MDK_PANEL_HOSTS", "panel.example")
    env = PanelSettings.from_env()
    assert env.remote is True and env.allowed_hosts == (*LOCAL_HOSTS, "panel.example")
    for number, remote in enumerate((False, True)):
        folder = tmp_path / str(number)
        folder.mkdir()
        client, _, _ = make_client(folder, remote=remote)
        for code in ("pl", "en"):
            client.get(f"/jezyk/{code}")
            assert ("127.0.0.1" in client.get("/logowanie").text) is not remote, (code, remote)
        assert client.get("/logowanie", headers={"host": "obcy.example"}).status_code == 400


@pytest.mark.parametrize("broken", [False, True], ids=["dobry", "zepsuty"])
def test_walk_after_deployment(tmp_path, monkeypatch, capsys, broken):
    """Obchód panelu po wdrożeniu: znajduje ekran z błędem, a prawdziwych danych i ustawień nie dotyka."""
    config, data, docs = tmp_path / "config.yaml", tmp_path / "data", some_docs(tmp_path)
    write_config(config)
    data.mkdir()
    monkeypatch.setenv("MECZYDUPEK_CONFIG", str(config))
    monkeypatch.setenv("MECZYDUPEK_DATA", str(data))
    monkeypatch.setenv("MDK_PANEL_DOCS", str(docs))
    monkeypatch.setenv("MDK_PANEL_HOSTS", "panel.example")
    if broken:
        monkeypatch.setattr(PanelState, "plan", lambda self: 1 / 0)
    def files():
        return {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in docs.rglob("*") if p.is_file()}

    before, documents = config.read_bytes(), files()
    code = obchod_panelu.main()
    out = capsys.readouterr().out
    assert code == (1 if broken else 0), out
    assert [("BŁĄD / → 500" in out), ("BŁĄD /zadania → 500" in out)] == [broken, broken], out
    assert config.read_bytes() == before and list(data.iterdir()) == [] and files() == documents and len(documents) == 3
