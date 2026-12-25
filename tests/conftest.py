from __future__ import annotations

import sys
from datetime import date, datetime, time
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.calendar_pl import WorkCalendar  # noqa: E402
from app.config import Config  # noqa: E402
from app.i18n import set_language  # noqa: E402
from app.plan import Plan  # noqa: E402
from app.seed_items import FAKE_SCHEMA, plan_items, preview_config  # noqa: E402
from app.service import Service  # noqa: E402
from app.store import Store  # noqa: E402

TZ = ZoneInfo("Europe/Warsaw")
PEOPLE = ["Damian", "Bartek", "Michał", "Tomek", "Franek"]


def config_dict() -> dict[str, Any]:
    return {
        "jira": {"site": "https://test.atlassian.net", "cloud_id": "c1", "board_id": 2},
        "discord": {"guild_id": 1, "channel_id": 2, "team_role": "zespol"},
        "people": {
            "Damian": {"role": "koordynacja", "assign_tasks": False, "jira_account_id": "acc-damian", "discord_id": 100},
            "Bartek": {"discord_id": 101},
            "Michał": {"discord_id": 102},
            "Tomek": {"discord_id": 103},
            "Franek": {"discord_id": 104},
        },
        "leaders": {
            "R1": "Bartek", "R2": "Tomek", "R3": "Bartek", "R4": "Michał", "R5": "Michał", "R6": "Michał",
            "R7": "Bartek", "ORG": "Bartek", "P8": "Franek", "P9": "Tomek", "PR": "koordynacja",
            "DEC": "koordynacja",
        },
    }


@pytest.fixture(autouse=True)
def polish_by_default():
    """Język bota jest globalny (jeden na instalację) – każdy test zaczyna po polsku."""
    set_language("pl")
    yield
    set_language("pl")


@pytest.fixture
def cfg() -> Config:
    return preview_config(Config.model_validate(config_dict()))


@pytest.fixture(scope="session")
def plan() -> Plan:
    return Plan.load(ROOT / "data" / "plan_seed.json")


@pytest.fixture(scope="session")
def work() -> WorkCalendar:
    return WorkCalendar()


@pytest.fixture
def items(plan, cfg):
    return plan_items(plan.data, cfg)


def fixed(day: date, hour: int = 10):
    return lambda: datetime.combine(day, time(hour), TZ)


@pytest.fixture
def service(cfg, plan, work, items) -> Service:
    srv = Service(cfg, plan, Store(":memory:"), work, items=items, now=fixed(date(2026, 12, 1)))
    srv.store.set_json("baseline_done", [k for k, i in items.items() if i.done or i.kind == "idea"])
    return srv


def by_id(items, plan_id: str):
    return next(i for i in items.values() if i.plan_id == plan_id)


class FakeJira:
    """Atrapa Jiry w formacie REST – na tych samych ID co FAKE_SCHEMA."""

    def __init__(self, *, reverse_links: bool = False, unassignable: set[str] | None = None):
        self.unassignable = unassignable or set()
        self.issues: dict[str, dict] = {}
        self.comments: dict[str, list[dict]] = {}
        self.calls: list[tuple] = []
        self.reverse_links = reverse_links
        self.counter = 0
        self.schema = FAKE_SCHEMA

    def created_count(self) -> int:
        return sum(1 for c in self.calls if c[0] == "create_issue")

    # odczyt
    def search(self, jql, fields):
        return [self._copy(k) for k in self.issues]

    def get_issue(self, key, fields):
        import copy

        raw = self._copy(key)
        raw["fields"]["comment"] = {"comments": copy.deepcopy(self.comments.get(key, []))}
        return raw

    def _copy(self, key):
        import copy

        return copy.deepcopy(self.issues[key])

    def myself(self):
        return {"displayName": "Męczydupek"}

    def assignable_users(self, project_key):
        accounts = [f"plan:{name}" for name in PEOPLE if name != "Damian"] + ["acc-damian"]
        return [{"accountId": a} for a in accounts if a not in self.unassignable]

    def last_comment(self, key):
        return self.comments.get(key, [None])[-1]

    def transitions(self, key):
        return [{"id": f"t-{s}", "to": {"id": s}} for s in self.schema.statuses.values()]

    # zapis
    def create_issue(self, fields):
        self.calls.append(("create_issue", fields["summary"]))
        self.counter += 1
        key = f"PROJ-{self.counter}"
        raw = {
            "summary": fields["summary"],
            "issuetype": fields["issuetype"],
            "status": {"id": self.schema.statuses["todo"]},
            "assignee": fields.get("assignee"),
            "duedate": fields.get("duedate"),
            "labels": list(fields.get("labels", [])),
            "parent": fields.get("parent"),
            "issuelinks": [],
            "description": fields.get("description"),
            self.schema.field_start: fields.get(self.schema.field_start),
            self.schema.field_support: fields.get(self.schema.field_support),
            "created": "2026-11-28T12:00:00.000+0100",
            "updated": "2026-11-28T12:00:00.000+0100",
            "statuscategorychangedate": "2026-11-28T12:00:00.000+0100",
        }
        self.issues[key] = {"key": key, "fields": raw}
        return {"id": str(self.counter), "key": key}

    def edit_issue(self, key, *, fields=None, update=None, notify=True):
        self.calls.append(("edit_issue", key, fields, update, notify))
        raw = self.issues[key]["fields"]
        raw.update(fields or {})
        for change in (update or {}).get("labels", []):
            if "add" in change and change["add"] not in raw["labels"]:
                raw["labels"].append(change["add"])
            if "remove" in change and change["remove"] in raw["labels"]:
                raw["labels"].remove(change["remove"])
        for change in (update or {}).get("comment", []):
            if "add" in change:
                self.comments.setdefault(key, []).append({"body": change["add"]["body"]})

    def transition_to(self, key, status_id):
        self.calls.append(("transition", key, status_id))
        self.issues[key]["fields"]["status"] = {"id": status_id}

    def create_link(self, type_name, *, inward, outward):
        self.calls.append(("create_link", type_name, inward, outward))
        if self.reverse_links:
            inward, outward = outward, inward
        self.issues[inward]["fields"]["issuelinks"].append({"type": {"name": type_name}, "outwardIssue": {"key": outward}})
        self.issues[outward]["fields"]["issuelinks"].append({"type": {"name": type_name}, "inwardIssue": {"key": inward}})

    def add_comment(self, key, adf):
        self.calls.append(("comment", key))
        self.comments.setdefault(key, []).append({"body": adf})
