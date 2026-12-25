"""Dokumenty do indeksu: wybór plików, tekst, podział na fragmenty."""

from __future__ import annotations

from pathlib import Path

from ..i18n import tr

SUPPORTED = {".md", ".txt", ".docx", ".xlsx", ".pdf"}


def fold(text: str) -> str:
    return text.lower().translate(str.maketrans("ąćęłńóśźż", "acelnoszz"))


def list_documents(root: Path, exclude_patterns: list[str]) -> tuple[list[Path], list[tuple[Path, str]]]:
    """(do indeksu, pominięte z powodem). Nazwy bez względu na wielkość liter i polskie znaki."""
    included: list[Path] = []
    skipped: list[tuple[Path, str]] = []
    if not root.is_dir():
        return included, skipped
    patterns = [fold(p) for p in exclude_patterns]
    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        name = fold(str(path.relative_to(root)))
        if path.name.startswith((".", "~$")):
            continue
        match = next((p for p in patterns if p in name), None)
        if match:
            skipped.append((path, tr("nazwa zawiera „{match}”").format(match=match)))
        elif path.suffix.lower() not in SUPPORTED:
            skipped.append((path, tr("nieobsługiwany typ")))
        else:
            included.append(path)
    return included, skipped


def extract_text(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix in (".md", ".txt"):
        return path.read_text(encoding="utf-8", errors="replace")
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
