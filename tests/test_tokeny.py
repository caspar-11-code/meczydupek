import json
from datetime import date
from pathlib import Path

import pytest

import scripts.tokeny as tokeny
from app.config import ROOT, load_config


@pytest.fixture
def files(tmp_path, monkeypatch):
    text = (ROOT / "config" / "config.example.yaml").read_text(encoding="utf-8")
    text = text.replace('site: "https://……atlassian.net"', 'site: "https://x.atlassian.net"')
    text = text.replace('cloud_id: "……"', 'cloud_id: "abc"')
    config = tmp_path / "config.yaml"
    config.write_text(text, encoding="utf-8")
    env = tmp_path / ".env"
    env.write_text("# komentarz\nJIRA_TOKEN=\nDISCORD_TOKEN=stary\nMDK_UID=5\n", encoding="utf-8")
    monkeypatch.setenv("MECZYDUPEK_CONFIG", str(config))
    monkeypatch.setattr(tokeny, "ENV_PATH", env)
    monkeypatch.setattr(tokeny, "STATUS_PATH", tmp_path / "status.json")
    return config, env


def test_write_env_keeps_other_lines(files):
    _, env = files
    tokeny.write_env({"JIRA_TOKEN": "nowy-jira", "OLLAMA_GPU": "1"})
    lines = env.read_text(encoding="utf-8").splitlines()
    assert lines == ["# komentarz", "JIRA_TOKEN=nowy-jira", "DISCORD_TOKEN=stary", "MDK_UID=5", "OLLAMA_GPU=1"]


def test_update_config_fills_only_missing(files):
    config, _ = files
    done = tokeny.update_config("123456789012345678", date(2027, 11, 28))
    cfg = load_config(config)
    assert cfg.people["Damian"].discord_id == 123456789012345678
    assert cfg.jira.token_expires == date(2027, 11, 28)
    assert len(done) == 2
    assert tokeny.update_config("999", None) == []  # istniejącego ID nie nadpisuje
    assert load_config(config).people["Damian"].discord_id == 123456789012345678
    assert "# accountId z Jiry, ID z Discorda" in config.read_text(encoding="utf-8")


def test_status_never_contains_tokens(files, monkeypatch):
    _, env = files
    tokeny.write_env({"JIRA_TOKEN": "TAJNY-JIRA", "DISCORD_TOKEN": "TAJNY-DISCORD"})
    monkeypatch.setattr(tokeny, "test_jira", lambda cfg, t: (t == "TAJNY-JIRA", "OK"))
    monkeypatch.setattr(tokeny, "test_discord", lambda t: (True, "OK", "42"))
    ok, lines = tokeny.check_and_record(date(2027, 11, 28))
    status = tokeny.STATUS_PATH.read_text(encoding="utf-8")
    assert ok
    assert "TAJNY" not in status and "TAJNY" not in "\n".join(lines)
    assert json.loads(status)["token_jiry_wazny_do"] == "28/11/2027"


def test_empty_tokens_are_reported(files):
    assert tokeny.test_discord("") == (False, "brak tokenu", None)
    assert tokeny.clean('  "abc"  ') == "abc"


def test_env_path_is_the_bots_file(tmp_path, monkeypatch):
    monkeypatch.setenv("MECZYDUPEK_ENV", str(tmp_path / "nowy.env"))
    assert tokeny.env_path() == tmp_path / "nowy.env"  # wskazany plik, nawet gdy jeszcze go nie ma
    monkeypatch.delenv("MECZYDUPEK_ENV")
    monkeypatch.setattr(tokeny, "env_file", lambda: tmp_path / "katalog_bota.env")
    assert tokeny.env_path() == tmp_path / "katalog_bota.env"  # ten sam plik, który czyta bot
    monkeypatch.setattr(tokeny, "env_file", lambda: None)
    assert tokeny.env_path() == Path.home() / ".meczydupek" / ".env"  # gdy żadnego nie ma: poza folderem projektu
