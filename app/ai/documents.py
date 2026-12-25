"""Dokumenty do indeksu: wybór plików, tekst, podział na fragmenty, zapominanie usuniętych.

Bez numpy i Ollamy: korzysta z tego też panel administratora i bot z wyłączonym AI."""

from __future__ import annotations

import codecs
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

from ..i18n import tr

PLAIN = {".md", ".txt"}
SUPPORTED = PLAIN | {".docx", ".xlsx", ".pdf"}
# W bazie bota; zapisuje je tylko bot, panel czyta.
APPROVED_KEY = "ai_documents_approved"  # lista zatwierdzonych plików
INDEXED_KEY = "ai_documents_indexed"  # ostatnia przebudowa: plik → rozmiar, data zmiany, liczba fragmentów (None = nieczytelny)
REINDEX_ERROR_KEY = "ai_reindex_error"  # dlaczego ostatnia przebudowa się nie udała; pusty = udała się


def fold(text: str) -> str:
    return text.lower().translate(str.maketrans("ąćęłńóśźż", "acelnoszz"))


def relative_name(path: Path, root: Path) -> str:
    """Nazwa pliku na listach i w indeksie: ścieżka od katalogu dokumentów, zawsze z „/”."""
    return path.relative_to(root).as_posix()


def excluded_by(name: str, exclude_patterns: list[str]) -> str | None:
    """Wzorzec, przez który bot pomija plik o tej nazwie (bez względu na wielkość liter i polskie znaki)."""
    folded = fold(name)
    return next((p for p in map(fold, exclude_patterns) if p in folded), None)


def list_documents(root: Path, exclude_patterns: list[str]) -> tuple[list[Path], list[tuple[Path, str]]]:
    """(do indeksu, pominięte z powodem)."""
    included: list[Path] = []
    skipped: list[tuple[Path, str]] = []
    if not root.is_dir():
        return included, skipped
    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        if path.name.startswith((".", "~$")):
            continue
        match = excluded_by(relative_name(path, root), exclude_patterns)
        if match:
            skipped.append((path, tr("nazwa zawiera „{match}”").format(match=match)))
        elif path.suffix.lower() not in SUPPORTED:
            skipped.append((path, tr("nieobsługiwany typ")))
        else:
            included.append(path)
    return included, skipped


def file_stamp(path: Path) -> dict[str, int]:
    """Po tym widać, że plik ma nową wersję, której jeszcze nie ma w indeksie."""
    stat = path.stat()
    return {"size": stat.st_size, "mtime": stat.st_mtime_ns}


def forget_documents(store: Any, index_db: Path, names: list[str]) -> int:
    """Usunięte pliki znikają z listy zatwierdzonych i z indeksu. Zwraca liczbę usuniętych fragmentów."""
    gone = set(names)
    store.set_json(APPROVED_KEY, [n for n in store.get_json(APPROVED_KEY, []) if n not in gone])
    indexed = store.get_json(INDEXED_KEY)
    if indexed:
        store.set_json(INDEXED_KEY, {name: entry for name, entry in indexed.items() if name not in gone})
    if not index_db.exists():
        return 0
    with closing(sqlite3.connect(index_db, timeout=15)) as db, db:
        return sum(db.execute("DELETE FROM chunks WHERE ref = ?", (name,)).rowcount for name in sorted(gone))


def read_plain(path: Path) -> str:
    """Tekst z Notatnika bywa w UTF-16 albo w dawnym polskim kodowaniu Windows; reszta to UTF-8."""
    raw = path.read_bytes()
    if raw.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return raw.decode("utf-16", errors="replace")
    for encoding in ("utf-8-sig", "cp1250"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def extract_text(path: Path) -> str:
    """Bez żadnych limitów; pliki od ludzi czyta się przez reader.read_document."""
    suffix = path.suffix.lower()
    if suffix in PLAIN:
        return read_plain(path)
    if suffix == ".docx":
        from docx import Document

        document = Document(str(path))
        parts = [p.text for p in document.paragraphs]
        for table in document.tables:
            parts += [" | ".join(cell.text for cell in row.cells) for row in table.rows]
        return "\n".join(parts)
    if suffix == ".xlsx":
        from openpyxl import load_workbook

        book = load_workbook(path, read_only=True, data_only=True)
        parts = []
        for sheet in book.worksheets:
            parts.append(f"Arkusz: {sheet.title}")
            for row in sheet.iter_rows(values_only=True):
                values = [str(v) for v in row if v not in (None, "")]
                if values:
                    parts.append(" | ".join(values))
        book.close()
        return "\n".join(parts)
    if suffix == ".pdf":
        from pypdf import PdfReader

        return "\n".join(page.extract_text() or "" for page in PdfReader(str(path)).pages)
    return ""


def chunk_text(text: str, size: int = 1000, overlap: int = 150) -> list[str]:
    """Fragmenty ok. 800–1200 znaków z zakładką, cięte po akapitach lub zdaniach."""
    text = "\n".join(line.rstrip() for line in text.replace("\r\n", "\n").split("\n")).strip()
    chunks: list[str] = []
    start = 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            for separator in ("\n\n", "\n", ". ", " "):
                cut = text.rfind(separator, start + size // 2, end)
                if cut != -1:
                    end = cut + len(separator)
                    break
        chunk = text[start:end].strip()
        if chunk:
            chunks.append(chunk)
        if end >= len(text):
            break
        start = max(end - overlap, start + 1)
    return chunks
