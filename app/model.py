"""Element pracy z Jiry w postaci, której używa bot."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from typing import Any

from .adf import adf_to_text
from .discovery import Schema

TASK_ID_RE = re.compile(r"^((?:R[1-7]|P[89]|ORG|PR)-\d{2})(?=\s|$)")
DECISION_ID_RE = re.compile(r"^([ZUAS]\d+)(?=\s|$)")
SUBTASK_RE = re.compile(r"^([a-t])\)\s*")


def parse_plan_id(summary: str, kind: str, parent_plan_id: str | None = None) -> str | None:
    """ID z planu na początku tytułu: „R1-02 …”, „U3 …”, podzadanie „a) …” pod P8-01."""
    if kind == "task":
        match = TASK_ID_RE.match(summary)
        return match.group(1) if match else None
    if kind == "decision":
        match = DECISION_ID_RE.match(summary)
        return match.group(1) if match else None
    if kind == "subtask" and parent_plan_id:
        match = SUBTASK_RE.match(summary)
        return f"{parent_plan_id}/{match.group(1)}" if match else None
    return None


def epic_code(summary: str) -> str | None:
    """„R1 …” → R1, „Pkt 8 …” → P8, „Ustalenia …” → DEC."""
    match = re.match(r"^(R[1-7]|ORG|PR)(?=\s|$)", summary)
    if match:
        return match.group(1)
    match = re.match(r"^(?:Pkt|P)\s*([89])(?=\s|$)", summary, flags=re.IGNORECASE)
    if match:
        return f"P{match.group(1)}"
    if summary.startswith("Ustalenia"):
        return "DEC"
    return None


def title_without_id(summary: str) -> str:
    for pattern in (TASK_ID_RE, DECISION_ID_RE, SUBTASK_RE):
        match = pattern.match(summary)
        if match:
            return summary[match.end():].strip() or summary
    return summary


# Etykiety w Jirze (te same przy każdym języku bota).
ACCEPT_LABEL = "do-akceptacji"  # propozycja z /dodaj, czeka na /akceptuj
# „Gotowe + odrzucone”: pomysł zamknięty bez zadania (zwyczaj zespołu, docs/pl/02) albo propozycja z /dodaj odrzucona w panelu.
REJECTED_LABEL = "odrzucone"
# „Gotowe + nieaktualne”: zadanie albo decyzja, która w toku projektu straciła sens. Zamknięta, ale nie zrobiona.
OBSOLETE_LABEL = "nieaktualne"

# Dopisek /dodaj w opisie zadania, w obu językach bota i w starszym brzmieniu sprzed 0.2.2
# („Dodane 17/12/2026 przez Discord: Bartek. Czeka na akceptację …”). Imię pochodzi z ID konta Discorda (config.people),
# a u gościa z rolą zespołu to nazwa i konto: „Ola (@ola.k)”. Imię bierzemy zachłannie do OSTATNIEGO „. Czeka na akceptacj…”
# w wierszu: gość z nazwą „Michał. Czeka na akceptację” zostaje gościem („… (@konto)”), a nie Michałem z zespołu.
PROPOSAL_NOTE_RE = re.compile(
    r"(?:Dodane|Added)(?: (\d{2}/\d{2}/\d{4}))? (?:przez|via) Discord: (.+)\. (?:Czeka na akceptacj|Waiting for acceptance)"
)


def hidden_as_rejected(item: "Item") -> bool:
    """Odrzucone zadanie, podzadanie albo decyzja: zostaje w Jirze, ale bot go nie pokazuje. Powrót propozycji: w Jirze
    zdjąć „odrzucone”, dodać „do-akceptacji” i przenieść do Do zrobienia.
    Odrzucone pomysły bot widzi jak dotąd (zamknięte pomysły w indeksie AI i w podpowiedziach do nowych pomysłów)."""
    return REJECTED_LABEL in item.labels and item.kind in ("task", "subtask", "decision")


def proposal_author(description: str) -> str | None:
    """Kto dodał propozycję przez /dodaj – z dopisku bota na końcu opisu (ostatni pasujący, bo opis pisze zgłaszający)."""
    found = PROPOSAL_NOTE_RE.findall(description or "")
    return found[-1][1].strip() if found else None


@dataclass
class Item:
    key: str
    summary: str
    kind: str  # epic | task | subtask | decision | idea | other
    status_id: str
    status: str  # ideas | todo | in_progress | blocked | done
    plan_id: str | None = None
    assignee_id: str | None = None
    support_ids: list[str] = field(default_factory=list)
    start: date | None = None
    due: date | None = None
    labels: list[str] = field(default_factory=list)
    parent_key: str | None = None
    blocks: list[str] = field(default_factory=list)  # klucze, które ten element blokuje
    blocked_by: list[str] = field(default_factory=list)
    relates: list[str] = field(default_factory=list)
    created: datetime | None = None
    updated: datetime | None = None
    status_changed: datetime | None = None
    description: str = ""

    @property
    def done(self) -> bool:
        return self.status == "done"

    @property
    def obsolete(self) -> bool:
        """Zamknięte, bo straciło sens (/nieaktualne) – raporty nie liczą go jako zrobionego.

        Sama etykieta na otwartym zadaniu nic nie znaczy: ktoś mógł je w Jirze otworzyć na nowo."""
        return self.done and OBSOLETE_LABEL in self.labels

    @property
    def shown_status(self) -> str:
        """Klucz statusu do pokazania (STATUS_NAMES): „obsolete” zamiast „done”, gdy zadanie jest nieaktualne."""
        return "obsolete" if self.obsolete else self.status

    @property
    def ref(self) -> str:
        return self.plan_id or self.key

    @property
    def title(self) -> str:
        return title_without_id(self.summary)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        for name in ("start", "due", "created", "updated", "status_changed"):
            if data[name] is not None:
                data[name] = data[name].isoformat()
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Item":
        data = dict(data)
        for name in ("start", "due"):
            if data.get(name):
                data[name] = date.fromisoformat(data[name])
        for name in ("created", "updated", "status_changed"):
            if data.get(name):
                data[name] = datetime.fromisoformat(data[name])
        return cls(**data)


def issue_fields(schema: Schema) -> list[str]:
    return [
        "summary", "issuetype", "status", "assignee", "duedate", "labels", "parent", "issuelinks",
        "created", "updated", "statuscategorychangedate", "description",
        schema.field_start, schema.field_support,
    ]


def _date(value: str | None) -> date | None:
    return date.fromisoformat(value[:10]) if value else None


def _datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    # Jira: 2026-11-28T10:15:00.000+0100
    value = re.sub(r"([+-]\d{2})(\d{2})$", r"\1:\2", value)
    return datetime.fromisoformat(value)


def parse_issue(raw: dict[str, Any], schema: Schema) -> Item:
    fields = raw.get("fields", {})
    status = fields.get("status") or {}
    status_id = str(status.get("id", ""))
    item = Item(
        key=raw["key"],
        summary=fields.get("summary") or "",
        kind=schema.kind_of(str((fields.get("issuetype") or {}).get("id", ""))),
        status_id=status_id,
        status=schema.role_of(status_id),
        assignee_id=(fields.get("assignee") or {}).get("accountId"),
        support_ids=[u["accountId"] for u in (fields.get(schema.field_support) or []) if u.get("accountId")],
        start=_date(fields.get(schema.field_start)),
        due=_date(fields.get("duedate")),
        labels=list(fields.get("labels") or []),
        parent_key=(fields.get("parent") or {}).get("key"),
        created=_datetime(fields.get("created")),
        updated=_datetime(fields.get("updated")),
        status_changed=_datetime(fields.get("statuscategorychangedate")),
        description=adf_to_text(fields.get("description")),
    )
    for link in fields.get("issuelinks") or []:
        name = (link.get("type") or {}).get("name", "")
        # Wpis z outwardIssue: TEN element „blokuje” tamten; z inwardIssue: „jest blokowany przez”.
        if "outwardIssue" in link:
            other = link["outwardIssue"]["key"]
            (item.blocks if name == schema.link_blocks else item.relates).append(other)
        elif "inwardIssue" in link:
            other = link["inwardIssue"]["key"]
            (item.blocked_by if name == schema.link_blocks else item.relates).append(other)
    return item


def build_items(raws: list[dict[str, Any]], schema: Schema) -> dict[str, Item]:
    """Parsuje całą listę i uzupełnia ID z planu (podzadania potrzebują rodzica)."""
    items = {raw["key"]: parse_issue(raw, schema) for raw in raws}
    for item in items.values():
        if item.kind in ("task", "decision"):
            item.plan_id = parse_plan_id(item.summary, item.kind)
    for item in items.values():
        if item.kind == "subtask":
            parent = items.get(item.parent_key or "")
            item.plan_id = parse_plan_id(item.summary, "subtask", parent.plan_id if parent else None)
    return items
