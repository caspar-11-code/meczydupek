"""Skrót do panelu na pulpicie Windows (deploy/skrot_panelu.ps1): sam znajduje port, a cudzych skrótów nie nadpisuje.

Zawsze z -Pulpit, czyli w katalogu testu: prawdziwego pulpitu te testy nie dotykają."""

import shutil
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from app.config import ROOT

POWERSHELL = shutil.which("powershell") or shutil.which("pwsh")
pytestmark = pytest.mark.skipif(POWERSHELL is None, reason="brak PowerShella")
NAME = "Panel Męczydupka"


@pytest.fixture(scope="module")
def port():
    """Zamiast panelu: serwer, który tak samo odpowiada na /zdrowie."""
    class Panel(BaseHTTPRequestHandler):
        def do_GET(self):
            body = b"ok" if self.path == "/zdrowie" else b"<html></html>"
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Panel)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server.server_address[1]
    server.shutdown()


@pytest.fixture
def bot(tmp_path):
    """Katalog bota (tylko to, co czyta skrypt) i pusty pulpit."""
    for folder in ("deploy", "config", "app/panel/static", "pulpit"):
        (tmp_path / folder).mkdir(parents=True)
    for name in ("deploy/skrot_panelu.ps1", "docker-compose.yml", "app/panel/static/ikona-clock.ico", "app/panel/static/ikona-bell.ico"):
        shutil.copy(ROOT / name, tmp_path / name)
    (tmp_path / "config/config.yaml").write_text("language: pl\n", encoding="utf-8")
    return tmp_path


def run(bot, *args, wait=0):
    done = subprocess.run(
        [POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(bot / "deploy" / "skrot_panelu.ps1"),
         "-Pulpit", str(bot / "pulpit"), "-Czekaj", str(wait), *args], capture_output=True, timeout=60)
    return done.returncode, done.stdout.decode("utf-8", "replace") + done.stderr.decode("utf-8", "replace")


def shortcuts(bot):
    result = {}
    for file in (bot / "pulpit").iterdir():
        raw = file.read_bytes()
        lines = raw.decode("utf-16" if raw[:2] == b"\xff\xfe" else "ascii").splitlines()
        assert lines[0] == "[InternetShortcut]"
        result[file.name] = dict(line.split("=", 1) for line in lines[1:])
    return result


def override(bot, text):
    (bot / "docker-compose.override.yml").write_text(text, encoding="utf-8")


@pytest.mark.parametrize("panel", [
    '    ports: !override\n      - "127.0.0.1:{port}:8780"  # inny port\n',
    '    ports: !override ["127.0.0.1:{port}:8780"]\n    environment:\n      MDK_PANEL_PORT: "8780"\n',
    '    network_mode: host\n    ports: !reset []\n    environment:\n      MDK_PANEL_PORT: "{port}"\n',
    "    environment:\n      - MDK_PANEL_PORT={port}\n",
], ids=["mapowanie", "w-nawiasie", "siec-systemu", "lista"])
def test_port_comes_from_the_compose_files(bot, port, panel):
    override(bot, f'services:\n  bot:\n    ports: ["1111:1111"]\n  panel:\n{panel.format(port=port)}  ollama:\n    ports:\n      - "2222:2222"\n')
    code, _ = run(bot, "-Auto")
    icon = bot / "app/panel/static/ikona-clock.ico"
    assert code == 0 and shortcuts(bot) == {f"{NAME}.url": {"URL": f"http://localhost:{port}/", "IconFile": str(icon), "IconIndex": "0"}}


def test_name_and_icon_follow_the_bot(bot, port):
    (bot / "config/config.yaml").write_text("language: en\nicon: bell   # wybrana w panelu\n", encoding="utf-8")
    code, out = run(bot, "-Adres", f"127.0.0.1:{port}")
    [(name, link)] = shortcuts(bot).items()
    assert (code, name, link["URL"]) == (0, "AssPainer panel.url", f"http://127.0.0.1:{port}/") and link["IconFile"].endswith("ikona-bell.ico")
    assert "Desktop shortcut" in out and "not answering" not in out


def test_start_adds_it_once_and_leaves_other_shortcuts_alone(bot, port):
    override(bot, f"services:\n  panel:\n    environment:\n      MDK_PANEL_PORT: {port}\n")
    remote = "[InternetShortcut]\r\nURL=http://panel.example:8780/\r\n"
    other = bot / "pulpit" / f"{NAME}.url"
    other.write_bytes(remote.encode())
    assert run(bot, "-Auto")[0] == 0
    assert other.read_bytes() == remote.encode() and set(shortcuts(bot)) == {f"{NAME}.url", f"{NAME} (localhost {port}).url"}
    (bot / "pulpit" / f"{NAME} (localhost {port}).url").rename(bot / "pulpit" / "Mój panel.url")
    code, out = run(bot, "-Auto")
    assert (code, out.strip()) == (0, "") and set(shortcuts(bot)) == {f"{NAME}.url", "Mój panel.url"}


def test_without_a_running_panel(bot):
    # port 9 (discard) nie odpowiada; START wtedy milczy, a ręczne uruchomienie robi skrót i mówi, co zrobić
    code, out = run(bot, "-Auto", "-Adres", "http://127.0.0.1:9")
    assert (code, out.strip(), shortcuts(bot)) == (0, "", {})
    code, out = run(bot, "-Adres", "http://127.0.0.1:9/zadania")
    assert code == 0 and shortcuts(bot)[f"{NAME}.url"]["URL"] == "http://127.0.0.1:9/" and "nie odpowiada" in out


@pytest.mark.parametrize("address", ["ftp://panel.example", "http://kto:co@panel.example", "http://"])
def test_only_a_plain_web_address(bot, address):
    code, out = run(bot, "-Adres", address)
    assert code == 1 and "Podaj adres panelu" in out and not shortcuts(bot)
