"""Ekran „Wygląd”: cztery ikony bota, zapis w config, ta sama ikona w całym panelu, awatar na Discordzie przez bota."""

import re
from pathlib import Path
from types import SimpleNamespace

import discord
import pytest
import yaml

from app.bridge import AVATARS
from app.config import ICONS, Config, ConfigError, parse_config
from app.panel.i18n import TEXTS
from app.panel.icons import MARKS, mark_svg

from conftest import config_dict
from panel_helpers import logged_in, page_csrf
from test_bot import RecordingBot
from test_bridge import harness

STATIC = Path(__file__).resolve().parents[1] / "app" / "panel" / "static"


def digest(client) -> str:
    return re.search(r'name="wersja" value="([^"]*)"', client.get("/wyglad").text).group(1)


def save(client, **fields):
    data = {"csrf": page_csrf(client), "wersja": digest(client), **fields}
    return client.post("/wyglad", data=data)


def test_every_variant_has_its_files_and_texts():
    assert tuple(MARKS) == ICONS and Config.model_fields["icon"].default == ICONS[0] == "clock"
    for name in ICONS:
        assert (STATIC / f"ikona-{name}.svg").read_text(encoding="utf-8") == mark_svg(name) + "\n"
        image = (STATIC / f"awatar-{name}.png").read_bytes()
        assert image[:8] == b"\x89PNG\r\n\x1a\n" and image[16:24] == (512).to_bytes(4, "big") * 2
        assert len(image) < 200_000
        for texts in TEXTS.values():
            assert texts[f"mark_{name}"] and texts[f"mark_{name}_help"]


def test_every_text_used_on_the_screens_exists():
    panel = STATIC.parent
    sources = "\n".join(p.read_text(encoding="utf-8") for p in [*panel.glob("*.py"), *panel.glob("templates/*.html")])
    used = set(re.findall(r"""(?<![\w.])t\(\s*['"]([a-z0-9_]+)['"]\s*[,)]""", sources))
    assert len(used) > 200
    for texts in TEXTS.values():
        assert not used - set(texts)


def test_screen_shows_all_icons_with_the_current_one_checked(tmp_path):
    client, _, _ = logged_in(tmp_path)
    page = client.get("/wyglad").text
    assert re.findall(r'name="icon" value="(\w+)"', page) == list(ICONS)
    assert re.findall(r'name="icon" value="(\w+)" checked', page) == ["clock"]
    assert '<html lang="pl" data-icon="clock">' in page and 'href="/static/ikona-clock.svg?v=' in page
    assert re.search(r'href="/static/awatar-clock\.png\?v=[\d.]+" download', page)


def test_saved_icon_is_used_everywhere_also_before_sign_in(tmp_path):
    client, _, settings = logged_in(tmp_path)
    answer = save(client, icon="bell")
    assert (answer.status_code, answer.headers["location"]) == (303, "/wyglad?ok=saved")
    text = settings.config_file.read_text(encoding="utf-8")
    assert yaml.safe_load(text)["icon"] == "bell" and "komentarz musi przetrwać" in text
    for path in ("/wyglad?ok=saved", "/", "/zadania", "/historia"):
        page = client.get(path).text
        assert 'data-icon="bell"' in page and "/static/ikona-bell.svg" in page, path
    assert "Panel ma już nową ikonę" in client.get("/wyglad?ok=saved").text
    assert "ikona bota" in client.get("/historia").text
    client.cookies.clear()
    assert 'data-icon="bell"' in client.get("/logowanie").text


def test_unknown_icon_changes_nothing(tmp_path):
    client, _, settings = logged_in(tmp_path)
    before = settings.config_file.read_bytes()
    for wrong in ("", "smok", "../panel", "clock.svg"):
        assert save(client, icon=wrong, discord="1").headers["location"] == "/wyglad"
    assert settings.config_file.read_bytes() == before
    assert client.app.state.panel.requests(5) == []


def test_saving_needs_a_session_and_the_form_token(tmp_path):
    client, _, settings = logged_in(tmp_path)
    before = settings.config_file.read_bytes()
    assert client.post("/wyglad", data={"icon": "bell", "csrf": "obcy"}).status_code == 403
    client.cookies.clear()
    assert client.get("/wyglad").headers["location"].startswith("/logowanie")
    assert client.post("/wyglad", data={"icon": "bell"}).headers["location"].startswith("/logowanie")
    assert settings.config_file.read_bytes() == before


def test_avatar_request_goes_to_the_bot(tmp_path):
    client, _, _ = logged_in(tmp_path)
    answer = save(client, icon="woodpecker", discord="1")
    st = client.app.state.panel
    request = st.requests(1)[0]
    assert answer.headers["location"] == f"/wyglad?ok=saved&prosba={request['id']}"
    assert (request["kind"], request["args"], request["who"]) == ("avatar", {"icon": "woodpecker"}, "admin")
    assert "awatar na Discordzie · #" in client.get(answer.headers["location"]).text
    again = save(client, icon="woodpecker", discord="1")  # ta sama ikona, ale znów na Discorda
    assert again.headers["location"] == f"/wyglad?prosba={request['id'] + 1}"


def test_config_refuses_an_unknown_icon():
    assert parse_config(yaml.safe_dump(config_dict() | {"icon": "calendar"})).icon == "calendar"
    with pytest.raises(ConfigError) as wrong:
        parse_config(yaml.safe_dump(config_dict() | {"icon": "smok"}))
    assert "icon" in str(wrong.value)


# --- bot: prośba „avatar” (Discord podstawiony) -----------------------------------------------------


class FakeUser:
    def __init__(self, error=None):
        self.error, self.images = error, []

    async def edit(self, *, avatar):
        if self.error:
            raise self.error
        self.images.append(avatar)


def test_bot_sets_the_chosen_picture(tmp_path, plan, work, items, monkeypatch):
    user = FakeUser()

    async def run(h):
        monkeypatch.setattr(RecordingBot, "user", property(lambda self: user), raising=False)
        return [await h.bridge.handle("avatar", {"icon": "bell"}, "admin"), await h.bridge.handle("avatar", {}, "admin")]

    _, results = harness(tmp_path, plan, work, items, coroutine=run)
    assert [r["icon"] for r in results] == ["bell", "clock"]  # bez nazwy – ikona z config
    assert user.images == [(AVATARS / "awatar-bell.png").read_bytes(), (AVATARS / "awatar-clock.png").read_bytes()]
    assert results[0]["text"] == "Awatar na Discordzie zmieniony."


@pytest.mark.parametrize("name", ["smok", "../../../config/config", "bell.png"])
def test_bot_takes_only_known_icons(tmp_path, plan, work, items, monkeypatch, name):
    user = FakeUser()

    async def run(h):
        monkeypatch.setattr(RecordingBot, "user", property(lambda self: user), raising=False)
        with pytest.raises(ValueError, match="Nieznana ikona"):
            await h.bridge.handle("avatar", {"icon": name}, "admin")

    harness(tmp_path, plan, work, items, coroutine=run)
    assert user.images == []


def test_discord_refusal_is_a_readable_answer(tmp_path, plan, work, items, monkeypatch):
    response = SimpleNamespace(status=400, reason="Bad Request")
    limited = discord.HTTPException(response, {"code": 50035, "message": "You are changing your avatar too fast. Try again later."})

    async def run(h):
        answers = []
        for user in (FakeUser(limited), None):
            monkeypatch.setattr(RecordingBot, "user", property(lambda self, u=user: u), raising=False)
            store = h.bot.service.store
            number = store.add_panel_request("avatar", {"icon": "bell"}, "admin", h.bot.service.now())
            assert await h.bridge.process() == 1
            answers.append(store.panel_request(number))
        return answers

    _, (refused, offline) = harness(tmp_path, plan, work, items, coroutine=run)
    assert refused["status"] == offline["status"] == "error"
    assert refused["result"]["text"].startswith("Discord nie przyjął nowego awatara") and "too fast" in refused["result"]["text"]
    assert offline["result"]["text"].startswith("Bot nie jest jeszcze połączony z Discordem")
