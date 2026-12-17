"""Plan z plan_seed.json jako elementy Jiry – do podglądu wiadomości i testów bez Jiry."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from .config import Config
from .discovery import Schema
from .model import Item

STATUS_ROLE = {
    "Do zrobienia": "todo",
    "W toku": "in_progress",
    "Zablokowane": "blocked",
    "Gotowe": "done",
    "Pomysły": "ideas",
}

FAKE_SCHEMA = Schema(
    project_key="PROJ",
    project_id="10000",
    types={"epic": "1", "task": "2", "subtask": "3", "decision": "4", "idea": "5"},
    statuses={"ideas": "s0", "todo": "s1", "in_progress": "s2", "blocked": "s3", "done": "s4"},
    categories={"s0": "new", "s1": "new", "s2": "indeterminate", "s3": "indeterminate", "s4": "done"},
    field_start="customfield_start",
    field_support="customfield_support",
    link_blocks="Blocks",
    link_relates="Relates",
)


def preview_config(cfg: Config) -> Config:
    """Kopia configu, w której każdej osobie (poza koordynacją) odpowiada sztuczne konto Jiry."""
    copy = cfg.model_copy(deep=True)
    for name, person in copy.people.items():
        if person.assign_tasks and name != copy.coordinator:
            person.jira_account_id = f"plan:{name}"
    return copy


def plan_items(data: dict[str, Any], cfg: Config) -> dict[str, Item]:
    created = datetime(2026, 11, 28, 12, 0, tzinfo=ZoneInfo(cfg.timezone))
    items: dict[str, Item] = {}
    by_id: dict[str, str] = {}
    counter = 0

    def account(name: str | None) -> str | None:
        person = cfg.people.get(name or "")
        return person.jira_account_id if person and name != cfg.coordinator else None

    def add(plan_id: str, entry: dict, kind: str, parent: str | None = None) -> Item:
        nonlocal counter
        counter += 1
        key = f"PROJ-{counter}"
        role = STATUS_ROLE.get(entry.get("status") or "Do zrobienia", "todo")
        item = Item(
            key=key,
            summary=entry["tytul"],
            kind=kind,
            status_id=FAKE_SCHEMA.statuses[role],
            status=role,
            plan_id=plan_id if kind in ("task", "subtask", "decision") else None,
            assignee_id=account(entry.get("przypisany")),
            support_ids=[a for a in (account(n) for n in entry.get("wsparcie") or []) if a],
            start=date.fromisoformat(entry["start"]) if entry.get("start") else None,
            due=date.fromisoformat(entry["termin"]) if entry.get("termin") else None,
            labels=list(entry.get("etykiety") or []),
            parent_key=by_id.get(parent) if parent else None,
            created=created,
            updated=created,
            status_changed=created,
            description=entry.get("opis") or "",
        )
        items[key] = item
        by_id[plan_id] = key
        return item

    for epic in data["epiki"]:
        add(epic["klucz_planu"], epic, "epic")
    for task in data["zadania"]:
        add(task["id"], task, "task", task["epik"])
    for sub in data["podzadania"]:
        add(sub["id"], sub, "subtask", sub["rodzic"])
    for decision in data["decyzje"]:
        add(decision["id"], decision, "decision", "DEC")
    for number, idea in enumerate(data["pomysly"], start=1):
        add(f"pomysl:{number}", idea, "idea")

    for first, second in data["powiazania"]["blokuje"]:
        items[by_id[first]].blocks.append(by_id[second])
        items[by_id[second]].blocked_by.append(by_id[first])
    for first, second in data["powiazania"]["powiazane"]:
        items[by_id[first]].relates.append(by_id[second])
        items[by_id[second]].relates.append(by_id[first])
    return items
