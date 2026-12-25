"""Etykiety sterujące botem w Jirze zgodnie z planem (`zespol`, `przypomnij-raz`).

    python tools/etykiety.py           # dry-run: co się zmieni
    python tools/etykiety.py --zapisz

Dla pozycji z planu dodaje brakujące i zdejmuje zbędne etykiety sterujące, zdejmuje nieużywaną
`koordynacja` i ustawia termin epiku z planu. Innych pól nie rusza i niczego nie usuwa.
Zmiany bez e-maili do zespołu.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import data_dir, load_config, load_secrets  # noqa: E402
from app.discovery import discover  # noqa: E402
from app.jira_client import JiraClient  # noqa: E402
from tools.jira_seed import Seeder  # noqa: E402

CONTROL = ("zespol", "przypomnij-raz")
OBSOLETE = ("koordynacja",)


def planned_changes(seeder: Seeder) -> list[tuple[str, str, dict]]:
    """(klucz, opis, argumenty edit_issue)."""
    wanted = {}
    epic_due = {}
    for entry in seeder.entries:
        key = seeder.key_of(entry.plan_id)
        if not key:
            continue
        wanted[key] = set(entry.data.get("etykiety") or [])
        if entry.kind == "epic" and entry.data.get("termin"):
            epic_due[key] = entry.data["termin"]
    changes = []
    for key, item in sorted(seeder.items.items(), key=lambda kv: int(kv[0].split("-")[1])):
        labels, words, fields = [], [], {}
        plan_labels = wanted.get(key)
        for label in OBSOLETE:
            if label in item.labels:
                labels.append({"remove": label})
                words.append(f"− {label}")
        if plan_labels is not None:
            for label in CONTROL:
                if label in plan_labels and label not in item.labels:
                    labels.append({"add": label})
                    words.append(f"+ {label}")
                elif label not in plan_labels and label in item.labels:
                    labels.append({"remove": label})
                    words.append(f"− {label}")
        if key in epic_due and item.due != date.fromisoformat(epic_due[key]):
            fields["duedate"] = epic_due[key]
            before = f"{item.due:%d/%m/%Y}" if item.due else "–"
            words.append(f"termin {before} → {date.fromisoformat(epic_due[key]):%d/%m/%Y}")
        if labels or fields:
            kwargs = {}
            if labels:
                kwargs["update"] = {"labels": labels}
            if fields:
                kwargs["fields"] = fields
            changes.append((key, f"{item.ref}: {', '.join(words)}", kwargs))
    return changes


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Etykiety sterujące botem")
    parser.add_argument("--zapisz", action="store_true", help="bez tego tylko dry-run")
    args = parser.parse_args(argv)
    cfg = load_config()
    data = data_dir()
    client = JiraClient(cfg.jira.base_url, load_secrets().jira_token)
    plan = json.loads((data / "plan_seed.json").read_text(encoding="utf-8"))
    seeder = Seeder(client, discover(client, cfg), plan, cfg, data / "jira_map.json")
    seeder.load()
    changes = planned_changes(seeder)
    for key, text, kwargs in changes:
        print(f"  {key} {text}")
        if args.zapisz:
            client.edit_issue(key, notify=False, **kwargs)
    print(f"{'Zmieniono' if args.zapisz else 'Do zmiany (dry-run)'}: {len(changes)}")
    client.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
