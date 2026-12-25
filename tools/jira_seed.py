"""Import planu (data/plan_seed.json) do Jiry. Specyfikacja: docs/pl/03_IMPORT_PLANU.md.

    python tools/jira_seed.py                  # --dry-run: tylko raport, nic nie zapisuje
    python tools/jira_seed.py --dry-run --offline   # bez tokenu: raport z samego planu
    python tools/jira_seed.py --test-powiazan  # jedna para R1-01 → R1-02 i sprawdzenie kierunku
    python tools/jira_seed.py --utworz         # brakujące elementy i powiązania
    python tools/jira_seed.py --osoby          # osoby przypisane i „Wsparcie” tam, gdzie puste
    python tools/jira_seed.py --osoby --dry-run  # najpierw: co zostanie uzupełnione
    python tools/jira_seed.py --sprawdz        # porównanie Jiry z planem
    python tools/jira_seed.py --aktualizuj --dry-run  # zmiany w planie (np. po spotkaniu): co się zmieni
    python tools/jira_seed.py --aktualizuj     # nowe elementy, statusy, etykiety bota, osoby, terminy,
                                               # komentarze z ustaleniami (pole „ustalenie”: tekst albo lista
                                               # tekstów – każdy to osobny komentarz), powiązania
    python tools/jira_seed.py --przejmij ORG-07=PROJ-166 --dry-run   # element założony ręcznie w Jirze staje
                                               # się pozycją planu: tytuł, typ, epik (opis tylko, gdy pusty)

Skrypt niczego nie usuwa. --aktualizuj zmienia tylko to, co ustala plan (zmiany zespołu sprawdza
najpierw --sprawdz), a edycje robi bez e-maili do zespołu.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Callable

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.adf import adf_to_text, text_to_adf  # noqa: E402
from app.config import Config, ConfigError, data_dir, load_config, load_secrets  # noqa: E402
from app.discovery import Schema, SchemaError, discover  # noqa: E402
from app.jira_client import JiraClient, JiraError  # noqa: E402
from app.model import DECISION_ID_RE, TASK_ID_RE, Item, build_items, epic_code, issue_fields  # noqa: E402
from app.seed_items import STATUS_ROLE  # noqa: E402

KIND_LABELS = {"epic": "epiki", "task": "zadania", "subtask": "podzadania", "decision": "decyzje", "idea": "pomysły"}
TYPE_NAMES = {"task": "Zadanie", "subtask": "Podzadanie", "decision": "Decyzja"}
LINK_LABELS = {"blokuje": "„blokuje”", "powiazane": "„powiązane”"}
STATUS_NAMES = {"todo": "Do zrobienia", "in_progress": "W toku", "blocked": "Zablokowane", "done": "Gotowe", "ideas": "Pomysły"}
# Etykiety, które ustala plan (--aktualizuj zdejmuje je, gdy plan ich już nie ma); inne zostają.
MANAGED_LABELS = {"do-ustalenia", "ustalone", "do-potwierdzenia", "do-sprawdzenia", "partner", "zespol", "do-przypisania",
                  "liderzy", "przypomnij-raz", "koordynacja"}
SUMMARY_LIMIT = 255


@dataclass(frozen=True)
class Entry:
    plan_id: str
    kind: str
    data: dict
    parent: str | None = None

    @property
    def title(self) -> str:
        return self.data["tytul"][:SUMMARY_LIMIT]


def plan_entries(plan: dict[str, Any]) -> list[Entry]:
    """Kolejność tworzenia: epiki → zadania → podzadania → decyzje → pomysły."""
    entries = [Entry(e["klucz_planu"], "epic", e) for e in plan["epiki"]]
    entries += [Entry(t["id"], "task", t, t["epik"]) for t in plan["zadania"]]
    entries += [Entry(s["id"], "subtask", s, s["rodzic"]) for s in plan["podzadania"]]
    entries += [Entry(d["id"], "decision", d, "DEC") for d in plan["decyzje"]]
    entries += [Entry(f"pomysl:{n}", "idea", i) for n, i in enumerate(plan["pomysly"], start=1)]
    return entries


def decision_notes(data: dict[str, Any]) -> list[str]:
    """Pole „ustalenie”: tekst albo lista tekstów (np. z kolejnych spotkań) – każdy to osobny komentarz w Jirze."""
    value = data.get("ustalenie")
    if not value:
        return []
    return [value] if isinstance(value, str) else [text for text in value if text]


def plan_links(plan: dict[str, Any]) -> list[tuple[str, str, str]]:
    links = plan["powiazania"]
    return [("blokuje", a, b) for a, b in links["blokuje"]] + [("powiazane", a, b) for a, b in links["powiazane"]]


class Seeder:
    def __init__(
        self,
        client: Any,
        schema: Schema | None,
        plan: dict[str, Any],
        cfg: Config,
        map_path: Path,
        out: Callable[[str], None] = print,
    ):
        self.client = client
        self.schema = schema
        self.plan = plan
        self.cfg = cfg
        self.map_path = map_path
        self.pending_path = map_path.with_name("import_status_pending.json")
        self.out = out
        self.entries = plan_entries(plan)
        self.by_id = {e.plan_id: e for e in self.entries}
        self.items: dict[str, Item] = {}
        self.mapping: dict[str, str] = self._read(map_path, {})
        self.pending: list[str] = self._read(self.pending_path, [])

    # --- stan -----------------------------------------------------------

    @staticmethod
    def _read(path: Path, default):
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default

    def _save_mapping(self) -> None:
        self.map_path.write_text(json.dumps(self.mapping, ensure_ascii=False, indent=1), encoding="utf-8")
        if self.pending:
            self.pending_path.write_text(json.dumps(self.pending), encoding="utf-8")
        elif self.pending_path.exists():
            self.pending_path.unlink()

    def load(self) -> None:
        if self.client is None:
            self.items = {}
            return
        jql = f'project = "{self.schema.project_key}" ORDER BY created ASC'
        self.items = build_items(self.client.search(jql, issue_fields(self.schema)), self.schema)

    def refresh(self, key: str) -> Item:
        raw = self.client.get_issue(key, issue_fields(self.schema))
        item = build_items([raw], self.schema)[key]
        self.items[key] = item
        return item

    # --- dopasowanie planu do Jiry ---------------------------------------

    def key_of(self, plan_id: str) -> str | None:
        mapped = self.mapping.get(plan_id)
        if mapped and mapped in self.items:
            return mapped
        entry = self.by_id[plan_id]
        found = self._match(entry)
        return found.key if found else None

    def _match(self, entry: Entry) -> Item | None:
        values = self.items.values()
        if entry.kind == "epic":
            return next(
                (i for i in values if i.kind == "epic" and (i.summary == entry.title or epic_code(i.summary) == entry.plan_id)),
                None,
            )
        if entry.kind == "subtask":
            parent = self.key_of(entry.parent)
            letter = entry.plan_id.split("/")[-1] + ")"
            return next((i for i in values if parent and i.parent_key == parent and i.summary.startswith(letter)), None)
        if entry.kind == "idea":
            return next((i for i in values if i.summary == entry.title), None)
        # Zadania i decyzje: to samo ID na początku tytułu (typ mógł ktoś zmienić).
        for item in values:
            match = TASK_ID_RE.match(item.summary) or DECISION_ID_RE.match(item.summary)
            if match and match.group(1) == entry.plan_id:
                return item
        return None

    def missing(self) -> list[Entry]:
        return [e for e in self.entries if not self.key_of(e.plan_id)]

    def has_link(self, kind: str, first: str, second: str) -> bool:
        a, b = self.key_of(first), self.key_of(second)
        if not a or not b:
            return False
        if kind == "blokuje":
            return b in self.items[a].blocks or a in self.items[b].blocked_by
        return b in self.items[a].relates or a in self.items[b].relates

    def missing_links(self) -> list[tuple[str, str, str]]:
        return [link for link in plan_links(self.plan) if not self.has_link(*link)]

    # --- pola --------------------------------------------------------------

    def account(self, name: str | None) -> str | None:
        """Konto Jiry osoby z planu; „koordynacja”/koordynator nigdy nie jest przypisywany."""
        person = self.cfg.people.get(name or "")
        if not person or not person.assign_tasks or name == self.cfg.coordinator:
            return None
        return person.jira_account_id

    def support_accounts(self, entry: Entry) -> list[str]:
        if entry.kind not in ("task", "decision"):
            return []
        return [a for a in (self.account(n) for n in entry.data.get("wsparcie") or []) if a]

    def fields_for(self, entry: Entry) -> dict[str, Any]:
        data = entry.data
        fields: dict[str, Any] = {
            "project": {"id": self.schema.project_id},
            "issuetype": {"id": self.schema.types[entry.kind]},
            "summary": entry.title,
        }
        if data.get("opis"):
            fields["description"] = text_to_adf(data["opis"])
        if data.get("etykiety"):
            fields["labels"] = data["etykiety"]
        if entry.parent:
            parent = self.key_of(entry.parent)
            if not parent:
                raise JiraError(0, f"{entry.plan_id}: brak elementu nadrzędnego {entry.parent}")
            fields["parent"] = {"key": parent}
        if data.get("termin"):
            fields["duedate"] = data["termin"]
        if data.get("start"):
            fields[self.schema.field_start] = data["start"]
        if self.account(data.get("przypisany")):
            fields["assignee"] = {"accountId": self.account(data.get("przypisany"))}
        support = self.support_accounts(entry)
        if support:
            fields[self.schema.field_support] = [{"accountId": a} for a in support]
        return fields

    def target_role(self, entry: Entry) -> str:
        if entry.kind == "epic":
            return "todo"
        return STATUS_ROLE.get(entry.data.get("status") or "Do zrobienia", "todo")

    # --- zapis -----------------------------------------------------------

    def create(self, entry: Entry) -> str:
        created = self.client.create_issue(self.fields_for(entry))
        key = created["key"]
        self.mapping[entry.plan_id] = key
        if self.target_role(entry) != "todo":
            self.pending.append(entry.plan_id)
        self._save_mapping()
        self.refresh(key)
        self.out(f"  utworzono {key}: {entry.title}")
        return key

    def apply_pending_statuses(self) -> None:
        for plan_id in list(self.pending):
            entry = self.by_id[plan_id]
            key = self.key_of(plan_id)
            role = self.target_role(entry)
            if key and self.items[key].status != role:
                self.client.transition_to(key, self.schema.statuses[role])
                self.refresh(key)
            self.pending.remove(plan_id)
            self._save_mapping()

    def link(self, kind: str, first: str, second: str) -> None:
        type_name = self.schema.link_blocks if kind == "blokuje" else self.schema.link_relates
        a, b = self.key_of(first), self.key_of(second)
        # inwardIssue „blokuje” outwardIssue – sprawdzane testem pary przed resztą.
        self.client.create_link(type_name, inward=a, outward=b)
        if kind == "blokuje":
            self.items[a].blocks.append(b)
            self.items[b].blocked_by.append(a)
        else:
            self.items[a].relates.append(b)
            self.items[b].relates.append(a)

    def pair_test(self) -> bool:
        """Jedna para R1-01 → R1-02 i sprawdzenie w Jirze, że R1-01 „blokuje” R1-02."""
        for plan_id in ("R1", "R1-01", "R1-02"):
            if not self.key_of(plan_id):
                self.create(self.by_id[plan_id])
        first, second = self.key_of("R1-01"), self.key_of("R1-02")
        if not self.has_link("blokuje", "R1-01", "R1-02") and not self.has_link("blokuje", "R1-02", "R1-01"):
            type_name = self.schema.link_blocks
            self.client.create_link(type_name, inward=first, outward=second)
        a, b = self.refresh(first), self.refresh(second)
        if second in a.blocks and first in b.blocked_by:
            self.out(f"Kierunek OK: {first} (R1-01) „blokuje” {second} (R1-02). Sprawdź: {self.cfg.jira.site}/browse/{first}")
            return True
        self.out(
            f"BŁĄD kierunku: {first} nie blokuje {second}. Usuń ręcznie powiązanie między nimi w Jirze "
            "i zgłoś to – reszty powiązań nie tworzę."
        )
        return False

    def run_create(self) -> bool:
        if not self.pair_test():
            return False
        todo = self.missing()
        self.out(f"Elementów do utworzenia: {len(todo)}")
        for entry in todo:
            self.create(entry)
        self.apply_pending_statuses()
        links = self.missing_links()
        self.out(f"Powiązań do utworzenia: {len(links)}")
        for index, link in enumerate(links, start=1):
            self.link(*link)
            if index % 20 == 0:
                self.out(f"  powiązania: {index}/{len(links)}")
        self.out("Gotowe. Teraz: python tools/jira_seed.py --sprawdz")
        return True

    def run_people(self, apply: bool = True) -> int:
        """Uzupełnia puste osoby przypisane i „Wsparcie”; niczego nie nadpisuje."""
        assignable = {u["accountId"] for u in self.client.assignable_users(self.schema.project_key)}
        names = {p.jira_account_id: n for n, p in self.cfg.people.items() if p.jira_account_id}
        counts: Counter = Counter()
        skipped: Counter = Counter()
        changed = 0
        for entry in self.entries:
            key = self.key_of(entry.plan_id)
            if not key or entry.kind == "idea":
                continue
            item = self.items[key]
            fields: dict[str, Any] = {}
            account = self.account(entry.data.get("przypisany"))
            if account and not item.assignee_id:
                if account in assignable:
                    fields["assignee"] = {"accountId": account}
                    counts[names[account]] += 1
                else:
                    skipped[names[account]] += 1
            support = self.support_accounts(entry)
            if support and not item.support_ids:
                if set(support) <= assignable:
                    fields[self.schema.field_support] = [{"accountId": a} for a in support]
                else:
                    for missing in set(support) - assignable:
                        skipped[names[missing]] += 1
            if fields:
                if apply:
                    self.client.edit_issue(key, fields=fields, notify=False)  # bez lawiny e-maili
                changed += 1
        verb = "Uzupełniono" if apply else "Do uzupełnienia"
        self.out(f"{verb} elementów: {changed}")
        if counts:
            self.out("  osoba przypisana: " + ", ".join(f"{n} ({c})" for n, c in counts.most_common()))
        if skipped:
            self.out(
                "  pominięte (konta jeszcze nie przyjmują przypisań, np. nieprzyjęte zaproszenie): "
                + ", ".join(f"{n} ({c})" for n, c in skipped.most_common())
            )
        return changed

    # --- aktualizacja według planu (np. po spotkaniu zespołu) -------------

    def comment_texts(self, key: str) -> list[str]:
        raw = self.client.get_issue(key, ["comment"])
        comments = ((raw.get("fields") or {}).get("comment") or {}).get("comments") or []
        return [adf_to_text(c.get("body")) for c in comments]

    def plan_changes(self, entry: Entry, item: Item) -> tuple[dict[str, Any], list[str]]:
        """Pola, które trzeba zmienić, żeby element odpowiadał planowi (tytułu i opisu nie rusza)."""
        data, fields, notes = entry.data, {}, []
        want, have = set(data.get("etykiety") or []), set(item.labels)
        labels = (have - (MANAGED_LABELS - want)) | want
        if labels != have:
            fields["labels"] = sorted(labels)
            notes.append("etykiety " + " ".join([f"+{x}" for x in sorted(labels - have)] + [f"−{x}" for x in sorted(have - labels)]))
        account = self.account(data.get("przypisany"))
        if account and item.assignee_id != account:
            fields["assignee"] = {"accountId": account}
            notes.append(f"osoba: {data['przypisany']}")
        support = self.support_accounts(entry)
        if support and set(item.support_ids) != set(support):
            fields[self.schema.field_support] = [{"accountId": a} for a in support]
            notes.append("wsparcie: " + ", ".join(data["wsparcie"]))
        if data.get("termin") and item.due != date.fromisoformat(data["termin"]):
            fields["duedate"] = data["termin"]
            notes.append(f"termin: {data['termin']}")
        if entry.kind != "subtask" and data.get("start") and item.start != date.fromisoformat(data["start"]):
            fields[self.schema.field_start] = data["start"]
            notes.append(f"start: {data['start']}")
        return fields, notes

    def run_update(self, apply: bool = True) -> int:
        """Jira jak w planie: nowe elementy, etykiety bota, osoby, terminy, statusy, komentarze z ustaleniami
        i powiązania. Osoby dochodzą edycją bez e-maili; niczego nie usuwa."""
        changes = 0
        created: set[str] = set()  # dalsze zmiany nowych elementów liczą się razem z ich utworzeniem
        for entry in self.missing():
            changes += 1
            self.out(f"  nowy [{KIND_LABELS[entry.kind]}] {entry.title}")
            if apply:
                fields = self.fields_for(entry)
                fields.pop("assignee", None)
                fields.pop(self.schema.field_support, None)
                key = self.client.create_issue(fields)["key"]
                self.mapping[entry.plan_id] = key
                self._save_mapping()
                self.refresh(key)
                created.add(key)
        for entry in self.entries:
            key = self.key_of(entry.plan_id)
            if not key:
                continue
            fields, notes = self.plan_changes(entry, self.items[key])
            role = self.target_role(entry)
            move = entry.kind != "epic" and self.items[key].status != role
            if move:
                notes.append(f"status: {STATUS_NAMES[role]}")
            texts = decision_notes(entry.data)
            existing = self.comment_texts(key) if texts else []
            new = [text for text in texts if not any(text[:80] in t for t in existing)]
            if new:
                notes.append("komentarz z ustaleniem" if len(new) == 1 else f"komentarze z ustaleniami: {len(new)}")
            if not notes:
                continue
            changes += key not in created
            self.out(f"  {entry.plan_id} ({key}): " + "; ".join(notes))
            if not apply:
                continue
            comments = [{"comment": [{"add": {"body": text_to_adf(text)}}]} for text in new]
            if fields or comments:  # bez e-maili
                self.client.edit_issue(key, fields=fields or None, update=comments[0] if comments else None, notify=False)
                for extra in comments[1:]:
                    self.client.edit_issue(key, update=extra, notify=False)
            if move:
                self.client.transition_to(key, self.schema.statuses[role])
            self.refresh(key)
        for link in self.missing_links():
            changes += 1
            self.out(f"  powiązanie {LINK_LABELS[link[0]]}: {link[1]} → {link[2]}")
            if apply:
                self.link(*link)
        return changes

    def run_adopt(self, pairs: list[tuple[str, str]], apply: bool = True) -> int:
        """--przejmij ID=KLUCZ: element założony ręcznie w Jirze staje się pozycją planu – mapowanie ID → klucz,
        tytuł, typ i epik jak w planie, opis tylko wtedy, gdy w Jirze jest pusty. Etykiety, osoby, terminy,
        status, komentarze i powiązania zrobi potem --aktualizuj. Edycje bez e-maili; niczego nie usuwa."""
        changes = 0
        for plan_id, key in pairs:
            entry = self.by_id.get(plan_id)
            if entry is None or entry.kind not in TYPE_NAMES:
                raise JiraError(0, f"{plan_id}: w planie nie ma takiego zadania, podzadania ani decyzji")
            item = self.items.get(key)
            if item is None:
                raise JiraError(0, f"{key}: nie ma takiego elementu w projekcie")
            current = self.key_of(plan_id)
            if current and current != key:
                raise JiraError(0, f"{plan_id}: w Jirze jest już {current}")
            taken = next((p for p, k in self.mapping.items() if k == key and p != plan_id), None)
            if taken:
                raise JiraError(0, f"{key}: to już pozycja planu {taken}")
            fields: dict[str, Any] = {}
            notes: list[str] = []
            if item.summary != entry.title:
                fields["summary"] = entry.title
                notes.append(f"tytuł „{entry.title}”")
            if item.kind != entry.kind:
                fields["issuetype"] = {"id": self.schema.types[entry.kind]}
                notes.append(f"typ: {TYPE_NAMES[entry.kind]}")
            parent = self.key_of(entry.parent) if entry.parent else None
            if parent and item.parent_key != parent:
                fields["parent"] = {"key": parent}
                notes.append(f"nadrzędny: {entry.parent} ({parent})")
            if not (item.description or "").strip() and entry.data.get("opis"):
                fields["description"] = text_to_adf(entry.data["opis"])
                notes.append("opis z planu")
            changes += 1
            self.out(f"  {plan_id} ← {key}: " + ("; ".join(notes) or "tylko mapowanie"))
            if not apply:
                continue
            if fields:
                self.client.edit_issue(key, fields=fields, notify=False)
            self.mapping[plan_id] = key
            self._save_mapping()
            self.refresh(key)
        return changes

    # --- raporty ---------------------------------------------------------

    def missing_accounts(self) -> Counter:
        counts: Counter = Counter()
        for entry in self.entries:
            names = [entry.data.get("przypisany")] + list(entry.data.get("wsparcie") or [])
            for name in names:
                person = self.cfg.people.get(name or "")
                if person and person.assign_tasks and name != self.cfg.coordinator and not person.jira_account_id:
                    counts[name] += 1
        return counts

    def dry_run_report(self, *, titles: bool = True) -> None:
        missing = self.missing()
        total = Counter(e.kind for e in self.entries)
        to_create = Counter(e.kind for e in missing)
        self.out(f"Projekt {self.cfg.jira.project_key}: elementów w Jirze {len(self.items)}.")
        self.out("Do utworzenia (brakuje / w planie):")
        for kind, label in KIND_LABELS.items():
            self.out(f"  {label}: {to_create[kind]} / {total[kind]}")
        links = self.missing_links()
        all_links = plan_links(self.plan)
        for kind, label in LINK_LABELS.items():
            self.out(f"  powiązania {label}: {sum(1 for x in links if x[0] == kind)} / {sum(1 for x in all_links if x[0] == kind)}")
        statuses = Counter(self.target_role(e) for e in missing if self.target_role(e) != "todo")
        self.out("Statusy po utworzeniu: " + (", ".join(f"{STATUS_NAMES[k]}: {v}" for k, v in statuses.items()) or "bez zmian"))
        accounts = self.missing_accounts()
        if accounts:
            self.out(
                "Bez konta Jiry w config (pola zostaną puste, uzupełni je --osoby po dołączeniu): "
                + ", ".join(f"{name} ({count})" for name, count in accounts.items())
            )
        team = [e.plan_id for e in self.entries if "zespol" in (e.data.get("etykiety") or []) and not e.data.get("przypisany")]
        self.out(f"Pozycje dla całego zespołu (bez osoby przypisanej): {len(team)}.")
        if titles:
            self.out("\nTytuły do utworzenia:")
            for entry in missing:
                self.out(f"  [{entry.kind}] {entry.title}")

    def check(self) -> list[str]:
        """Różnice między Jirą a planem (bez zapisu)."""
        problems: list[str] = []
        for entry in self.entries:
            key = self.key_of(entry.plan_id)
            if not key:
                problems.append(f"brak: {entry.plan_id} {entry.title}")
                continue
            item, data = self.items[key], entry.data
            prefix = f"{entry.plan_id} ({key})"
            if item.summary != entry.title:
                problems.append(f"{prefix}: inny tytuł: „{item.summary}”")
            expected_start = date.fromisoformat(data["start"]) if data.get("start") else None
            expected_due = date.fromisoformat(data["termin"]) if data.get("termin") else None
            if entry.kind != "subtask" and item.start != expected_start:
                problems.append(f"{prefix}: start {item.start} zamiast {expected_start}")
            if item.due != expected_due:
                problems.append(f"{prefix}: termin {item.due} zamiast {expected_due}")
            lacking = set(data.get("etykiety") or []) - set(item.labels)
            if lacking:
                problems.append(f"{prefix}: brak etykiet {', '.join(sorted(lacking))}")
            if entry.kind != "epic" and item.status != self.target_role(entry):
                problems.append(f"{prefix}: status {item.status} zamiast {self.target_role(entry)}")
            if entry.parent and item.parent_key != self.key_of(entry.parent):
                problems.append(f"{prefix}: inny element nadrzędny")
            account = self.account(data.get("przypisany"))
            if account and item.assignee_id != account:
                problems.append(f"{prefix}: inna osoba przypisana")
            if entry.plan_id.startswith("pomysl:"):
                continue
            support = self.support_accounts(entry)
            if support and set(item.support_ids) != set(support):
                problems.append(f"{prefix}: inne „Wsparcie”")
        for kind, first, second in self.missing_links():
            problems.append(f"brak powiązania {LINK_LABELS[kind]}: {first} → {second}")
        return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Import planu PROJ do Jiry")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--test-powiazan", action="store_true")
    mode.add_argument("--utworz", action="store_true")
    mode.add_argument("--osoby", action="store_true")
    mode.add_argument("--sprawdz", action="store_true")
    mode.add_argument("--aktualizuj", action="store_true")
    mode.add_argument(
        "--przejmij", nargs="+", metavar="ID=KLUCZ",
        help="element założony ręcznie w Jirze jako pozycja planu, np. ORG-07=PROJ-166 (najpierw z --dry-run)",
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="nic nie zapisuje (domyślnie bez trybu); z --utworz, --osoby albo --aktualizuj pokazuje, co by zrobił",
    )
    parser.add_argument("--offline", action="store_true", help="dry-run bez połączenia z Jirą")
    parser.add_argument("--bez-tytulow", action="store_true")
    args = parser.parse_args(argv)
    writes = (args.test_powiazan or args.utworz or args.osoby or args.aktualizuj or args.przejmij) and not args.dry_run
    if args.offline and (writes or args.sprawdz or args.przejmij):
        parser.error("--offline działa tylko z --dry-run (bez --sprawdz i --przejmij)")
    pairs: list[tuple[str, str]] = []
    for pair in args.przejmij or []:
        plan_id, sep, key = pair.partition("=")
        if not sep or not plan_id or not key:
            parser.error(f"--przejmij: oczekiwano ID=KLUCZ, np. ORG-07=PROJ-166 (jest: {pair})")
        pairs.append((plan_id.strip(), key.strip().upper()))

    try:
        cfg = load_config()
    except ConfigError as exc:
        print(exc, file=sys.stderr)
        return 2
    data = data_dir()
    plan = json.loads((data / "plan_seed.json").read_text(encoding="utf-8"))
    lines: list[str] = []

    def out(text: str) -> None:
        print(text)
        lines.append(text)

    client = schema = None
    try:
        if not args.offline:
            secrets = load_secrets()
            client = JiraClient(cfg.jira.base_url, secrets.jira_token)
            schema = discover(client, cfg)
            me = client.myself()
            out(f"Połączenie OK jako: {me.get('displayName')}")
        seeder = Seeder(client, schema, plan, cfg, data / "jira_map.json", out)
        seeder.load()
        if args.test_powiazan and not args.dry_run:
            code = 0 if seeder.pair_test() else 1
        elif args.utworz and not args.dry_run:
            code = 0 if seeder.run_create() else 1
        elif args.osoby:
            seeder.run_people(apply=not args.dry_run)
            if args.dry_run:
                out("\nTo był --dry-run: nic nie zapisano.")
            code = 0
        elif args.aktualizuj:
            count = seeder.run_update(apply=not args.dry_run)
            out(f"{'Do zmiany' if args.dry_run else 'Zmieniono'}: {count}")
            out("\nTo był --dry-run: nic nie zapisano." if args.dry_run else "Teraz: python tools/jira_seed.py --sprawdz")
            code = 0
        elif args.przejmij:
            count = seeder.run_adopt(pairs, apply=not args.dry_run)
            out(f"{'Do przejęcia' if args.dry_run else 'Przejęto'}: {count}")
            out("\nTo był --dry-run: nic nie zapisano." if args.dry_run
                else "Teraz: python tools/jira_seed.py --aktualizuj --dry-run")
            code = 0
        elif args.sprawdz:
            problems = seeder.check()
            out(f"Różnic: {len(problems)}")
            for problem in problems:
                out(f"  {problem}")
            code = 1 if problems else 0
        else:
            seeder.dry_run_report(titles=not args.bez_tytulow)
            out("\nTo był --dry-run: nic nie zapisano.")
            code = 0
    except (JiraError, SchemaError) as exc:
        out(str(exc))
        code = 1
    finally:
        if lines:
            # Raport z importu nie jest nadpisywany przez dry-run ani sprawdzenie.
            report = (
                ("import_aktualizacja_dry_run.txt" if args.dry_run else "import_aktualizacja.txt") if args.aktualizuj
                else ("import_przejecie_dry_run.txt" if args.dry_run else "import_przejecie.txt") if args.przejmij
                else "import_dry_run.txt" if args.dry_run
                else "import_raport.txt" if args.utworz
                else "import_sprawdz.txt" if args.sprawdz
                else "import_osoby.txt" if args.osoby
                else "import_test_powiazan.txt" if args.test_powiazan
                else "import_dry_run.txt"
            )
            (data / report).write_text("\n".join(lines) + "\n", encoding="utf-8")
        if client is not None:
            client.close()
    return code


if __name__ == "__main__":
    sys.exit(main())
