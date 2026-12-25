"""Wykrywanie ID typów, statusów, pól i powiązań w projekcie (po ID i kategoriach, nie po nazwach)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .config import Config
from .i18n import tr

KINDS = ("epic", "task", "subtask", "decision", "idea")
STATUSES = ("ideas", "todo", "in_progress", "blocked", "done")
START_NAMES = ("start date", "data rozpoczęcia", "data startu")
TASK_NAMES = ("zadanie", "task")  # typ „Zadanie” po polsku albo „Task” po angielsku


class SchemaError(Exception):
    """W projekcie Jiry brakuje czegoś, czego potrzebuje bot."""


@dataclass(frozen=True)
class Schema:
    project_key: str
    project_id: str
    types: dict[str, str]  # rodzaj -> ID typu
    statuses: dict[str, str]  # rola -> ID statusu
    categories: dict[str, str]  # ID statusu -> new | indeterminate | done
    field_start: str
    field_support: str
    link_blocks: str
    link_relates: str

    def kind_of(self, type_id: str) -> str:
        for kind, known in self.types.items():
            if str(type_id) == known:
                return kind
        return "other"

    def role_of(self, status_id: str) -> str:
        for role, known in self.statuses.items():
            if str(status_id) == known:
                return role
        category = self.categories.get(str(status_id), "new")
        return {"new": "todo", "indeterminate": "in_progress", "done": "done"}.get(category, "todo")


def _pick(candidates: list[str], what: str, errors: list[str]) -> str:
    if len(candidates) == 1:
        return candidates[0]
    if not candidates:
        errors.append(tr("brak: {what}").format(what=what))
    else:
        errors.append(tr("niejednoznaczne: {what} (kandydaci: {ids}) – wpisz ID w jira.ids").format(
            what=what, ids=", ".join(candidates)
        ))
    return ""


def discover(client: Any, cfg: Config) -> Schema:
    names = cfg.jira.custom_names
    overrides = cfg.jira.ids
    key = cfg.jira.project_key
    project = client.project(key)
    types = project.get("issueTypes", [])
    statuses: dict[str, dict] = {}
    for entry in client.project_statuses(key):
        for status in entry.get("statuses", []):
            statuses[str(status["id"])] = status
    errors: list[str] = []

    type_ids: dict[str, str] = {}
    known_types = {str(t["id"]): t for t in types}
    matchers = {
        "epic": lambda t: t.get("hierarchyLevel") == 1,
        "subtask": lambda t: bool(t.get("subtask")),
        "decision": lambda t: t["name"] == names.decision_type,
        "idea": lambda t: t["name"] == names.idea_type,
        "task": lambda t: t.get("hierarchyLevel", 0) == 0 and t["name"].lower() in TASK_NAMES,
    }
    for kind in KINDS:
        if kind in overrides.types:
            if overrides.types[kind] not in known_types:
                errors.append(tr("typ {kind}: ID {id} nie istnieje w projekcie").format(kind=kind, id=overrides.types[kind]))
            type_ids[kind] = overrides.types[kind]
        else:
            found = [str(t["id"]) for t in types if matchers[kind](t)]
            type_ids[kind] = _pick(found, tr("typ pracy „{kind}”").format(kind=kind), errors)

    categories = {sid: s["statusCategory"]["key"] for sid, s in statuses.items()}
    status_ids: dict[str, str] = {}

    def by_name(name: str) -> list[str]:
        return [sid for sid, s in statuses.items() if s["name"] == name]

    def by_category(category: str, excluded: set[str]) -> list[str]:
        return [sid for sid, c in categories.items() if c == category and sid not in excluded]

    for role in STATUSES:
        if role in overrides.statuses:
            if overrides.statuses[role] not in statuses:
                errors.append(tr("status {role}: ID {id} nie istnieje w projekcie").format(role=role, id=overrides.statuses[role]))
            status_ids[role] = overrides.statuses[role]
    if "ideas" not in status_ids:
        status_ids["ideas"] = _pick(by_name(names.ideas_status), tr("status „{name}”").format(name=names.ideas_status), errors)
    if "blocked" not in status_ids:
        status_ids["blocked"] = _pick(
            by_name(names.blocked_status), tr("status „{name}”").format(name=names.blocked_status), errors
        )
    taken = {status_ids.get("ideas", ""), status_ids.get("blocked", "")}
    for role, category, label in (
        ("todo", "new", "Do zrobienia"),
        ("in_progress", "indeterminate", "W toku"),
        ("done", "done", "Gotowe"),
    ):
        if role not in status_ids:
            status_ids[role] = _pick(by_category(category, taken), tr("status „{name}”").format(name=tr(label)), errors)

    fields: dict[str, str] = dict(overrides.fields)
    if type_ids.get("task") and ({"start", "support"} - set(fields)):
        meta = client.createmeta_fields(key, type_ids["task"])
        by_id = {f.get("fieldId") or f.get("key"): f.get("name", "") for f in meta}
        if "start" not in fields:
            found = [fid for fid, n in by_id.items() if n.lower() in START_NAMES]
            fields["start"] = _pick(found, tr("pole daty startu na typie Zadanie"), errors)
        if "support" not in fields:
            found = [fid for fid, n in by_id.items() if n == names.support_field]
            fields["support"] = _pick(found, tr("pole „{name}” na typie Zadanie").format(name=names.support_field), errors)

    link_names = {t["name"].lower(): t["name"] for t in client.link_types()}
    for wanted in ("blocks", "relates"):
        if wanted not in link_names:
            errors.append(tr("typ powiązania „{name}” – włącz powiązania w Jirze").format(name=wanted))

    if errors:
        raise SchemaError(tr("Projekt Jiry wymaga poprawek:") + "\n- " + "\n- ".join(errors))

    return Schema(
        project_key=key,
        project_id=str(project["id"]),
        types=type_ids,
        statuses=status_ids,
        categories=categories,
        field_start=fields["start"],
        field_support=fields["support"],
        link_blocks=link_names["blocks"],
        link_relates=link_names["relates"],
    )
