"""Szablony wiadomości po polsku. Najwyżej jedno emoji na wiadomość, daty DD/MM/RRRR."""

from __future__ import annotations

import re
from datetime import date

from .model import Item

DISCORD_LIMIT = 2000

STATUS_NAMES = {
    "ideas": "Pomysły",
    "todo": "Do zrobienia",
    "in_progress": "W toku",
    "blocked": "Zablokowane",
    "done": "Gotowe",
}

KIND_NAMES = {
    "epic": "Epik",
    "task": "Zadanie",
    "subtask": "Podzadanie",
    "decision": "Decyzja",
    "idea": "Pomysł",
    "other": "Element",
}


def fmt_date(day: date | None) -> str:
    return day.strftime("%d/%m/%Y") if day else "–"


def fmt_month(day: date) -> str:
    return day.strftime("%m/%Y")


def plural(count: int, one: str, few: str, many: str) -> str:
    if count == 1:
        return one
    if count % 10 in (2, 3, 4) and count % 100 not in (12, 13, 14):
        return few
    return many


def workdays(count: int) -> str:
    return f"{count} {plural(count, 'dzień roboczy', 'dni robocze', 'dni roboczych')}"


def in_days(due: date, today: date) -> str:
    delta = (due - today).days
    if delta == 0:
        return "dziś"
    if delta == 1:
        return "jutro"
    return f"za {delta} {plural(delta, 'dzień', 'dni', 'dni')}"


def escape(text: str) -> str:
    """Tytuły z Jiry nie mogą psuć formatowania ani pingować."""
    text = re.sub(r"([\\*_~`|\[\]])", r"\\\1", text)
    return text.replace("@", "@​")


def shorten(text: str, limit: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


class Formatter:
    def __init__(self, site: str):
        self.site = site.rstrip("/")

    def url(self, key: str) -> str:
        return f"{self.site}/browse/{key}"

    def ref(self, item: Item) -> str:
        """Klikalny identyfikator (bez podglądu linku)."""
        return f"[{item.ref}](<{self.url(item.key)}>)"

    def label(self, item: Item, title_limit: int = 90) -> str:
        return f"{self.ref(item)} „{escape(shorten(item.title, title_limit))}”"


def split_message(text: str, limit: int = DISCORD_LIMIT) -> list[str]:
    """Dzieli długą wiadomość po liniach (limit Discorda: 2000 znaków)."""
    chunks: list[str] = []
    current = ""
    for line in text.split("\n"):
        while len(line) > limit:
            cut = line.rfind(" ", 0, limit)
            cut = cut if cut > limit // 2 else limit
            if current:
                chunks.append(current)
                current = ""
            chunks.append(line[:cut])
            line = line[cut:].lstrip()
        candidate = f"{current}\n{line}" if current else line
        if len(candidate) > limit:
            chunks.append(current)
            current = line
        else:
            current = candidate
    if current.strip():
        chunks.append(current)
    return chunks
