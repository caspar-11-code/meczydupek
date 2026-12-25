"""Pliki bazy wiedzy z panelu: sprawdzenie nazwy i zawartości, zapis do katalogu dokumentów, usunięcie.

Z nazwy podanej przez przeglądarkę zostaje tylko ostatnia część, a katalog leży zwykle na dysku Windows, więc nazwa musi
być dozwolona także tam. Zapis idzie przez ukryty plik tymczasowy w tym samym katalogu i podmianę: bot nigdy nie zobaczy
połowy dokumentu. Usunąć można tylko plik, który jest na liście odczytanej z katalogu.
"""

from __future__ import annotations

import codecs
import os
import re
import secrets
import shutil
import threading
import time
import unicodedata
import zipfile
from contextlib import suppress
from pathlib import Path
from typing import BinaryIO

from ..ai.documents import SUPPORTED, excluded_by, list_documents, relative_name

MB = 1024 * 1024
MAX_FILE = 25 * MB
MAX_FILES = 20
MAX_TOTAL = 100 * MB  # wszystkie pliki jednego wysłania
MAX_UNPACKED = 300 * MB  # .docx i .xlsx to archiwa; bot rozpakowuje je do pamięci
MAX_NAME = 120
TEMP_PREFIX = ".wgrywanie-"  # nazwy z kropką bot i panel pomijają
OFFICE_FOLDER = {".docx": "word/", ".xlsx": "xl/"}
RESERVED = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$", *(f"{port}{n}" for port in ("COM", "LPT") for n in range(1, 10))}

_lock = threading.Lock()  # panel to jeden proces: dwa wysłania naraz nie wejdą sobie w drogę


class Refused(Exception):
    """Pliku nie zapisano albo nie usunięto. `key` i `values` to powód do pokazania (teksty `doc_…` w i18n.py)."""

    def __init__(self, key: str, **values):
        super().__init__(key)
        self.key = key
        self.values = values


def last_part(raw: str) -> str:
    return unicodedata.normalize("NFC", re.split(r"[/\\]", raw or "")[-1])


def clean_name(raw: str) -> str:
    name = "".join(" " if unicodedata.category(c) == "Zs" else c for c in last_part(raw)).strip()
    stem = unicodedata.normalize("NFKC", name.split(".")[0]).strip().upper()
    hidden = any(unicodedata.category(c)[0] == "C" or unicodedata.category(c) in ("Zl", "Zp") for c in name)
    if not name or hidden or name.startswith((".", "~$")) or re.search(r'[<>:"|?*]', name) or stem in RESERVED:
        raise Refused("doc_bad_name")
    if len(name) > MAX_NAME or len(name.encode()) > 2 * MAX_NAME:
        raise Refused("doc_long_name", max=MAX_NAME)
    return name


def _is_office(source: BinaryIO, folder: str) -> bool:
    try:
        with zipfile.ZipFile(source) as archive:
            parts = archive.infolist()
    except Exception:  # uszkodzone archiwum zgłasza bardzo różne błędy
        return False
    names = [p.filename for p in parts]
    return ("[Content_Types].xml" in names and any(n.startswith(folder) for n in names)
            and sum(p.file_size for p in parts) <= MAX_UNPACKED)


def _is_text(source: BinaryIO) -> bool:
    chunk = source.read(MB)
    if chunk.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return True
    while chunk:
        if b"\0" in chunk:
            return False
        chunk = source.read(MB)
    return True


def check_content(source: BinaryIO, suffix: str) -> None:
    """Zawartość musi pasować do rozszerzenia: innej bot i tak by nie przeczytał."""
    size = source.seek(0, os.SEEK_END)
    if not size:
        raise Refused("doc_empty")
    if size > MAX_FILE:
        raise Refused("doc_big", max=MAX_FILE // MB)
    source.seek(0)
    if suffix == ".pdf":
        good = b"%PDF-" in source.read(1024)
    elif suffix in OFFICE_FOLDER:
        good = _is_office(source, OFFICE_FOLDER[suffix])
    else:
        good = _is_text(source)
    if not good:
        raise Refused("doc_content")
    source.seek(0)


def writable(root: Path) -> bool:
    return os.access(root, os.W_OK | os.X_OK)


def _present(root: Path, name: str) -> Path | None:
    """Plik o tej samej nazwie bez względu na wielkość liter (tak widzi je Windows)."""
    same = [p for p in root.iterdir() if last_part(p.name).casefold() == name.casefold()]
    return min(same, key=lambda p: p.name != name, default=None)


def _write(source: BinaryIO, target: Path) -> None:
    for old in target.parent.glob(f"{TEMP_PREFIX}*"):  # po przerwanym wgrywaniu, np. restart w trakcie
        with suppress(OSError):
            if time.time() - old.stat().st_mtime > 3600:
                old.unlink()
    temp = target.with_name(f"{TEMP_PREFIX}{secrets.token_hex(8)}")
    try:
        with open(temp, "xb") as handle:
            shutil.copyfileobj(source, handle, MB)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, target)
    finally:
        with suppress(OSError):
            temp.unlink(missing_ok=True)


def save(root: Path, raw_name: str, source: BinaryIO, exclude_patterns: list[str], *, replace: bool) -> tuple[str, bool]:
    """Sprawdza i zapisuje jeden plik. Zwraca jego nazwę w katalogu i to, czy zastąpił poprzednią wersję."""
    name = clean_name(raw_name)
    suffix = Path(name).suffix.lower()
    if suffix not in SUPPORTED:
        raise Refused("doc_type")
    match = excluded_by(name, exclude_patterns)
    if match:
        raise Refused("doc_excluded", match=match)
    check_content(source, suffix)
    try:
        with _lock:
            present = _present(root, name)
            if present is None:
                if os.path.lexists(root / name):  # skrócona nazwa Windows (RAPORT~1.PDF) wskazuje inny plik
                    raise Refused("doc_bad_name")
                _write(source, root / name)
                return name, False
            if not replace:
                raise Refused("doc_exists")
            _write(source, present)  # nazwa zostaje, jaka była: bot rozpozna nową wersję znanego pliku
            return present.name, True
    except OSError as exc:
        raise Refused("doc_write") from exc


def delete(root: Path, name: str, exclude_patterns: list[str]) -> None:
    included, skipped = list_documents(root, exclude_patterns)
    path = next((p for p in [*included, *(p for p, _ in skipped)] if relative_name(p, root) == name), None)
    if path is None or not path.parent.resolve().is_relative_to(root.resolve()):
        raise Refused("doc_missing")
    try:
        with _lock:
            path.unlink()
    except FileNotFoundError:
        raise Refused("doc_missing") from None
    except OSError as exc:
        raise Refused("doc_delete") from exc
