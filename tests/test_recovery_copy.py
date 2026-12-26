"""Mały zestaw do odtworzenia bota na drugim dysku (deploy/kopia_na_dysk.ps1).

Drugi dysk udaje tu katalog testu. Zadania w Harmonogramie (-Codziennie, -Usun) te testy nie ruszają."""

import os
import re
import shutil
import subprocess
import zipfile

import pytest
import yaml
from conftest import config_dict

from app.config import ROOT, load_config
from app.plan import Plan

POWERSHELL = shutil.which("powershell") or shutil.which("pwsh")
pytestmark = pytest.mark.skipif(POWERSHELL is None, reason="brak PowerShella")
PRIVATE = "TEGO-NIE-KOPIUJ"
ZIP, OLD, HOWTO = "Meczydupek_odtworzenie.zip", "Meczydupek_odtworzenie_poprzednie.zip", "JAK_ODTWORZYC.txt"


@pytest.fixture
def bot(tmp_path):
    """Katalog bota jak na serwerze: program i ustawienia, a obok rzeczy, których w zestawie ma nie być."""
    folder = tmp_path / "bot"
    for name in ("app", "deploy", "docs", "scripts", "tools"):
        shutil.copytree(ROOT / name, folder / name, ignore=shutil.ignore_patterns("__pycache__"))
    for pattern in ("Dockerfile", ".dockerignore", ".env.example", "docker-compose.yml", "requirements*.txt", "RUNBOOK*.md", "*.bat"):
        for file in ROOT.glob(pattern):
            shutil.copy(file, folder)
    for name in ("config", "data", "dokumenty", "wsl"):
        (folder / name).mkdir()
    (folder / "config/config.yaml").write_text(yaml.safe_dump(config_dict(), allow_unicode=True, sort_keys=False), encoding="utf-8")
    shutil.copy(ROOT / "data/plan_seed.json", folder / "data")
    (folder / "docker-compose.override.yml").write_text("services: {}\n", encoding="utf-8")
    for name in (".env", ".env.stary", "hasla.txt", "kopia.zip", "app/.env", "config/config — kopia.yaml", "data/meczydupek.db", "dokumenty/Plan prac.docx", "wsl/ext4.vhdx"):
        (folder / name).write_text(PRIVATE, encoding="utf-8")
    return folder


def run(bot, target, *args):
    done = subprocess.run([POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(bot / "deploy/kopia_na_dysk.ps1"), "-Cel", str(target), *args],
                          capture_output=True, timeout=60, cwd=bot.parent)
    return done.returncode, done.stdout.decode("utf-8", "replace") + done.stderr.decode("utf-8", "replace")


def content(file):
    with zipfile.ZipFile(file) as archive:
        assert archive.testzip() is None
        return {name: archive.read(name) for name in archive.namelist()}


def test_set_is_enough_to_rebuild_the_bot_and_has_nothing_private(bot, tmp_path):
    disk = tmp_path / "dysk/kopia"
    code, text = run(bot, disk)
    assert code == 0, text
    assert sorted(f.name for f in disk.iterdir()) == [HOWTO, ZIP]
    files = content(disk / ZIP)
    assert all(data == (bot / name).read_bytes() for name, data in files.items())
    assert not [name for name, data in files.items() if PRIVATE.encode() in data]
    assert (disk / ZIP).stat().st_size < 1_500_000
    # wszystko, z czego powstaje obraz, i całe ustawienia
    copied = re.findall(r"^COPY (.+) \S+$", (ROOT / "Dockerfile").read_text(encoding="utf-8"), re.M)
    needed = {name for line in copied for name in line.split() if not name.startswith("--")}
    assert "app" in needed and all(any(f == name or f.startswith(name + "/") for f in files) for name in needed)
    assert {"docker-compose.yml", "docker-compose.override.yml", ".env.example", "config/config.yaml", "data/plan_seed.json", "deploy/wsl_przygotuj.sh"} <= set(files)
    assert not [name for name in files if name.startswith(("dokumenty/", "wsl/", "tests/"))]
    # z samego zestawu bot czyta ustawienia i plan
    with zipfile.ZipFile(disk / ZIP) as archive:
        archive.extractall(tmp_path / "nowy")
    assert load_config(tmp_path / "nowy/config/config.yaml").people
    assert Plan.load(tmp_path / "nowy/data/plan_seed.json")


def test_note_says_what_to_do_and_lists_documents(bot, tmp_path):
    assert run(bot, tmp_path / "kopia")[0] == 0
    raw = (tmp_path / "kopia" / HOWTO).read_bytes()
    text = raw.decode("utf-8-sig")
    version = re.search(r"meczydupek-bot:([\d.]+)", (ROOT / "docker-compose.yml").read_text(encoding="utf-8")).group(1)
    assert raw.startswith(b"\xef\xbb\xbf") and "\n" not in text.replace("\r\n", "")  # stary Notatnik
    assert re.search(rf"Stan z \d\d/\d\d/\d{{4}} \d\d:\d\d, wersja {re.escape(version)}\.", text) and "{" not in text
    assert "mode: live" in text and "(1)\r\n  Plan prac.docx" in text and PRIVATE not in text


def test_unchanged_bot_writes_nothing_and_a_change_keeps_the_previous_set(bot, tmp_path):
    disk = tmp_path / "kopia"
    disk.mkdir()
    (disk / "moje zdjecia.txt").write_text("cudzy plik", encoding="utf-8")
    assert run(bot, disk)[0] == 0
    before, stamp = content(disk / ZIP), (disk / ZIP).stat().st_mtime_ns
    code, text = run(bot, disk, "-Auto")
    assert code == 0 and "Bez zmian" in text and (disk / ZIP).stat().st_mtime_ns == stamp and not (disk / OLD).exists()

    config = bot / "config/config.yaml"
    config.write_text(config.read_text(encoding="utf-8") + "# zmiana\n", encoding="utf-8")
    assert run(bot, disk, "-Auto")[0] == 0
    assert content(disk / OLD) == before and content(disk / ZIP)["config/config.yaml"] == config.read_bytes()
    # uszkodzony ZIP zostaje zastąpiony, ale nie wypiera dobrego poprzedniego
    (disk / ZIP).write_bytes(b"PK zepsute")
    assert run(bot, disk, "-Auto")[0] == 0
    assert content(disk / OLD) == before and content(disk / ZIP)["config/config.yaml"] == config.read_bytes()
    assert sorted(f.name for f in disk.iterdir()) == [HOWTO, ZIP, OLD, "moje zdjecia.txt"]


@pytest.mark.parametrize("damage", ["pusty config", "zera w config", "brak planu", "token Jiry w config", "token Discorda w compose"])
def test_damaged_bot_or_a_token_does_not_touch_the_good_set(bot, tmp_path, damage):
    disk, config = tmp_path / "kopia", bot / "config/config.yaml"
    assert run(bot, disk)[0] == 0
    before = {f.name: f.read_bytes() for f in disk.iterdir()}
    if damage == "pusty config":
        config.write_bytes(b"")
    elif damage == "zera w config":
        config.write_bytes(b"\0" * 4000)
    elif damage == "brak planu":
        (bot / "data/plan_seed.json").unlink()
    elif damage == "token Jiry w config":
        config.write_text(config.read_text(encoding="utf-8") + "# ATATT3" + "x1Y2z3" * 6, encoding="utf-8")
    else:
        (bot / "docker-compose.override.yml").write_text("# M" + "x1Y2z3" * 4 + ".x1Y2z3." + "x1Y2z3" * 5, encoding="utf-8")
    code, text = run(bot, disk)
    assert code == 1 and "Kopia zostaje bez zmian" in text and "x1Y2z3" not in text
    assert {f.name: f.read_bytes() for f in disk.iterdir()} == before


def test_wrong_place_is_refused(bot, tmp_path):
    missing = [f"{letter}:\\kopia" for letter in "QRSTUVXYZ" if not os.path.exists(f"{letter}:\\")][:1] if os.name == "nt" else []
    for target in ["", "kopia", tmp_path.anchor, *missing]:
        code, text = run(bot, target)
        assert code == 1 and ("Podaj folder" in text or "Nie widze dysku" in text), (target, text)
    # zadanie w nocy nie zakłada folderu: pod tą samą literą może być czyjś inny dysk
    code, text = run(bot, tmp_path / "inny", "-Auto")
    assert code == 1 and "inny dysk" in text and not (tmp_path / "inny").exists()
    assert [f.name for f in tmp_path.iterdir()] == ["bot"]


@pytest.mark.skipif(os.name != "nt", reason="prawa do folderów Windows")
def test_folder_is_closed_for_other_accounts(bot, tmp_path):
    assert run(bot, tmp_path / "kopia")[0] == 0
    rights = subprocess.run(["icacls", str(tmp_path / "kopia")], capture_output=True, timeout=30).stdout
    assert rights.count(b"(OI)(CI)(F)") == 3 and b"(I)" not in rights
    assert subprocess.run(["icacls", str(tmp_path / "kopia" / ZIP)], capture_output=True, timeout=30).stdout.count(b"(I)(F)") == 3
