"""Dane z data/plan_seed.json: odpowiedzialni, etapy, kamienie milowe."""

from __future__ import annotations

import calendar
import json
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class Stage:
    name: str
    start: date
    end: date
    variant: str


@dataclass(frozen=True)
class Milestone:
    label: str  # np. „12/2026”
    start: date
    end: date
    name: str
    tasks: str
    variant: str


def variant_matches(entry_variant: str, configured: str) -> bool:
    """„Oba warianty” zawsze; „Bez przedłużenia” / „Tylko z przedłużeniem” wg configu."""
    if entry_variant.startswith("Bez"):
        return configured == "podstawowy"
    if entry_variant.startswith("Tylko"):
        return configured == "przedluzenie"
    return True


def _month(value: str, last: bool) -> date:
    month, year = (int(x) for x in value.split("/"))
    return date(year, month, calendar.monthrange(year, month)[1] if last else 1)


def parse_window(value: str) -> tuple[date, date]:
    """„12/2026–01/2027” → (01/12/2026, 31/01/2027)."""
    parts = re.split(r"\s*[–-]\s*", value.strip())
    first, last = parts[0], parts[-1]
    if "/" not in first:  # np. „02–03/2027”
        first = f"{first}/{last.split('/')[1]}"
    return _month(first, last=False), _month(last, last=True)


class Plan:
    def __init__(self, data: dict[str, Any]):
        self.data = data
        self.tasks: dict[str, dict] = {t["id"]: t for t in data.get("zadania", [])}
        self.decisions: dict[str, dict] = {d["id"]: d for d in data.get("decyzje", [])}

    @classmethod
    def load(cls, path: Path) -> "Plan":
        return cls(json.loads(path.read_text(encoding="utf-8")))

    def responsible_names(self, plan_id: str | None) -> list[str]:
        if not plan_id or plan_id not in self.tasks:
            return []
        return list(dict.fromkeys(self.tasks[plan_id].get("odpowiedzialni", [])))

    def stages(self, variant: str) -> list[Stage]:
        result = []
        for entry in self.data.get("etapy", []):
            if not variant_matches(entry.get("wariant", ""), variant):
                continue
            start, end = parse_window(entry["okno"])
            result.append(Stage(entry["etap"], start, end, entry.get("wariant", "")))
        return result

    def milestones(self, variant: str) -> list[Milestone]:
        result = []
        for entry in self.data.get("kamienie", []):
            if not variant_matches(entry.get("wariant", ""), variant):
                continue
            result.append(
                Milestone(
                    label=entry["termin_tekst"],
                    start=date.fromisoformat(entry["od"]),
                    end=date.fromisoformat(entry["do"]),
                    name=entry["nazwa"],
                    tasks=entry.get("zadania", ""),
                    variant=entry.get("wariant", ""),
                )
            )
        return sorted(result, key=lambda m: (m.end, m.start))
