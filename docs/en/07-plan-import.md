# 7. Plan import – `tools/jira_seed.py`

[Documentation index](../README.md) · Polish counterpart: [03 Import planu](../pl/03_IMPORT_PLANU.md)

Teams often start from a plan in a spreadsheet or a proposal. `tools/jira_seed.py` turns a JSON description of that
plan into Jira items and links, keeps Jira in line with it after every planning meeting, and tells you when the two
drift apart. It never deletes anything.

## Input

- `data/plan_seed.json` (structure below), `config/config.yaml`, `.env` (`JIRA_TOKEN`).
- Python 3.12 with `requirements.txt`. Works on Windows and Linux.

## `plan_seed.json` structure

| Key | Contents |
|---|---|
| `meta` | plan name, date, notes |
| `osoby`, `liderzy` | people and area leads (names as in `people` in the config) |
| `etapy`, `kamienie` | stages and milestones (used in the brief and the week overview) |
| `epiki[]` | `klucz_planu`, `tytul`, `opis`, `przypisany`, `start`, `termin`, `etykiety` |
| `zadania[]` | `id`, `epik`, `tytul`, `opis`, `odpowiedzialni`, `przypisany`, `wsparcie`, `start`, `termin`, `etykiety`, `zalezy_od`, `blokuje`, `sprawy`, `wariant`, `status`, optional `ustalenie` |
| `podzadania[]` | `id` (e.g. `P8-01/a`), `rodzic`, `tytul`, `opis`, `przypisany`, `etykiety`, `status` |
| `decyzje[]` | `id`, `rodzaj` (Z/U/A/S), `tytul`, `opis`, `status`, `etykiety`, `termin`, `przypisany`, `wsparcie`, `osoby`, `dotyczy`, optional `ustalenie` |
| `pomysly[]` | `tytul`, `opis`, `status` |
| `powiazania` | `blokuje`: pairs `[predecessor, successor]`; `powiazane`: pairs `[decision, task]` |

Dates in fields: `YYYY-MM-DD`; in descriptions: `DD/MM/YYYY`. Names map to accountIds through the config. The
coordinator is never put in the assignee or Support field – only a label.

`ustalenie` ("agreement") is a text or a list of texts from successive meetings. Each becomes a separate Jira comment,
added once.

The sample plan in this repository is fictional – use it as a template.

## Modes

| Command | What it does |
|---|---|
| `python tools/jira_seed.py` | **Dry run** (default): report what would be created, write nothing. |
| `--offline` | Dry run without connecting to Jira. |
| `--test-powiazan` | Create one "blocks" pair first and check the direction in Jira before the bulk run. |
| `--utworz` | Create missing items and links. |
| `--osoby` | Fill empty assignees and Support once the team has joined Jira. |
| `--sprawdz` | Compare Jira with the plan and list the differences, no writing. **0 differences = in sync.** |
| `--aktualizuj` (first with `--dry-run`) | After a plan change: create new items, set statuses, bot labels, people, dates, add agreement comments and missing links. Titles and descriptions are not changed. |
| `--przejmij ID=KEY …` (first with `--dry-run`) | Adopt an item created by hand in Jira as a plan item (e.g. `ORG-07=PROJ-166`): mapping, title, type and parent as in the plan; description only if empty in Jira. Then run `--aktualizuj`. |

Typical cycle after a planning meeting:

```bash
# edit the spreadsheet and data/plan_seed.json
python tools/jira_seed.py --aktualizuj --dry-run   # read the list of changes
python tools/jira_seed.py --aktualizuj             # apply (no e-mails)
python tools/jira_seed.py --sprawdz                # expect 0 differences
```

## How it works

1. **Discovery (read only):** project, work types (IDs), statuses and transitions, fields (start date, Support), link
   types ("Blocks", "Relates"). If something is missing, it stops with a message saying what to fix in Jira.
2. **Order:** epics → tasks (parent = epic) → subtasks (parent = task) → decisions (parent = decisions epic) → ideas →
   links → statuses.
3. **Descriptions** in Atlassian Document Format, one paragraph per line.
4. **Idempotent:** before creating, it looks for an item with the same ID at the start of the title (and in
   `data/jira_map.json`). If it exists, it is skipped – the team's changes are never overwritten. Only missing links are
   added.
5. **Never deletes** items or links.
6. **Rate limits:** creates items one by one and retries on HTTP 429 after `Retry-After`.
7. **Output:** `data/jira_map.json` (plan ID → Jira key) and a report `data/import_raport.txt`.

## Notes

- System type and status names depend on the language ("Task"/"Zadanie", "Done"/"Gotowe"); the tool maps by ID and
  status category.
- The start date field of a team-managed project is found by name ("Start date" / "Data rozpoczęcia").
- The bot uses the same Jira client as the tool.
