import dataclasses
from datetime import date

import pytest
import yaml

from app.adf import adf_to_text, text_to_adf
from app.config import ROOT, Config
from app.content_filter import REFUSAL, is_forbidden
from app.discovery import SchemaError, discover
from app.model import Item, build_items, epic_code, parse_plan_id
from app.people import People
from app.plan import parse_window
from app.seed_items import FAKE_SCHEMA

from conftest import by_id, config_dict


# --- ID z planu ---------------------------------------------------------------

@pytest.mark.parametrize(
    "summary,kind,parent,expected",
    [
        ("R1-02 Prototyp modułu", "task", None, "R1-02"),
        ("ORG-01 Repozytoria", "task", None, "ORG-01"),
        ("P8-01 Poprawki", "task", None, "P8-01"),
        ("PR-04 Warsztaty", "task", None, "PR-04"),
        ("R1-021 cos", "task", None, None),
        ("Nowe zadanie bez ID", "task", None, None),
        ("U3 Zasady", "decision", None, "U3"),
        ("Z10 Cos", "decision", None, "Z10"),
        ("a) Resize", "subtask", "P8-01", "P8-01/a"),
        ("c) Cos", "subtask", "R5-04", "R5-04/c"),
    ],
)
def test_parse_plan_id(summary, kind, parent, expected):
    assert parse_plan_id(summary, kind, parent) == expected


@pytest.mark.parametrize(
    "summary,code",
    [
        ("R1 Obszar prac 1", "R1"),
        ("Pkt 8 Poprawki zgłoszone przez użytkowników", "P8"),
        ("Pkt 9 Porządki w kodzie", "P9"),
        ("ORG Zadania organizacyjne", "ORG"),
        ("PR Prace w przedłużeniu (wariant do 11/2027)", "PR"),
        ("Ustalenia i sprawy do ustalenia", "DEC"),
        ("Inne", None),
    ],
)
def test_epic_code(summary, code):
    assert epic_code(summary) == code


def test_issue_links_and_roundtrip():
    raw = [
        {"key": "PROJ-1", "fields": {"summary": "R1-01 A", "issuetype": {"id": "2"}, "status": {"id": "s1"},
                                     "issuelinks": [{"type": {"name": "Blocks"}, "outwardIssue": {"key": "PROJ-2"}}],
                                     "duedate": "2026-12-31", "updated": "2026-11-28T10:00:00.000+0100",
                                     "customfield_support": [{"accountId": "x"}]}},
        {"key": "PROJ-2", "fields": {"summary": "R1-02 B", "issuetype": {"id": "2"}, "status": {"id": "s3"},
                                     "issuelinks": [{"type": {"name": "Blocks"}, "inwardIssue": {"key": "PROJ-1"}}]}},
    ]
    items = build_items(raw, FAKE_SCHEMA)
    assert items["PROJ-1"].blocks == ["PROJ-2"]
    assert items["PROJ-2"].blocked_by == ["PROJ-1"]
    assert items["PROJ-2"].status == "blocked"
    assert items["PROJ-1"].due == date(2026, 12, 31)
    assert items["PROJ-1"].support_ids == ["x"]
    assert items["PROJ-1"].updated.utcoffset().total_seconds() == 3600
    again = Item.from_dict(items["PROJ-1"].to_dict())
    assert again == items["PROJ-1"]


def test_adf_roundtrip():
    text = "Linia 1\n\nLinia 3"
    assert adf_to_text(text_to_adf(text)) == text


def test_parse_window():
    assert parse_window("12/2026–01/2027") == (date(2026, 12, 1), date(2027, 1, 31))
    assert parse_window("02–03/2027") == (date(2027, 2, 1), date(2027, 3, 31))


# --- odpowiedzialność ----------------------------------------------------------

def test_responsibility(cfg, plan, items):
    people = People(cfg, plan)
    r504 = by_id(items, "R5-04")
    assert people.responsible(r504, items) == ["Franek"]  # podział z 02/12/2026 (U11)
    # pusta osoba z etykietą do-przypisania → odpowiedzialni z planu
    waiting = dataclasses.replace(r504, assignee_id=None, labels=["do-przypisania"])
    assert people.responsible(waiting, items) == ["Franek"]
    assert people.responsible(by_id(items, "PR-01"), items) == ["Bartek", "Michał", "Tomek"]
    team = ["Bartek", "Michał", "Tomek", "Franek"]
    assert people.team() == team
    for plan_id in ("ORG-04", "ORG-06"):
        assert people.responsible(by_id(items, plan_id), items) == team
    assert people.responsible(by_id(items, "ORG-05"), items) == []  # przypomnij-raz
    for plan_id in ("Z8", "U9"):
        assert people.decision_people(by_id(items, plan_id), items) == team
    assert people.decision_people(by_id(items, "S5"), items) == ["Bartek"]
    assert people.public_names(team) == "zespół"
    assert people.public_names(["Damian", "Bartek"]) == "koordynacja, Bartek"
    r1 = by_id(items, "R1-01")
    assert people.responsible(r1, items) == ["Michał"]
    assert people.leader(r1, items) == "Bartek"
    assert people.escalation_target(r1, items) == "Bartek"
    r2 = by_id(items, "R1-02")  # lider sam odpowiada → koordynacja
    assert people.escalation_target(r2, items) == "Damian"
    unassigned = Item(key="PROJ-999", summary="Nowe", kind="task", status_id="s1", status="todo",
                      parent_key=next(i.key for i in items.values() if i.summary.startswith("R4 ")))
    assert people.responsible(unassigned, items) == ["Michał"]
    assert people.find("michał") == "Michał" and people.find("MICHAL") == "Michał"
    assert people.find("koordynacja") == "Damian"


# --- filtr treści -----------------------------------------------------------------

@pytest.mark.parametrize(
    "text",
    [
        "Ile godzin zajmie R1-02?", "ile to czasu potrwa", "Stawka za zadanie", "budżet projektu", "kosztorys",
        "to 100 zł", "to 100zł", "5000 PLN brutto", "umowa o dzieło", "nowe umowy", "estymacja zadania",
        "policz story points", "roboczogodziny", "osobomiesiące", "moje wynagrodzenie", "kto płaci",
        "ile kosztuje karta", "nadgodziny", "faktura", "godziny pracy",
    ],
)
def test_filter_blocks(text):
    assert is_forbidden(text)


@pytest.mark.parametrize(
    "text",
    [
        "detektor złożony z kilku modeli", "Zmniejszyć obraz przed analizą", "test 72 h na serwerze",
        "umówić spotkanie z partnerem", "umówimy się w poniedziałek", "w godzinach 08:00–18:00", "placówka testowa",
        "koszt obliczeniowy modelu", "in place resize", "stawianie serwera", "ścieżka $HOME",
    ],
)
def test_filter_allows(text):
    assert not is_forbidden(text)


def test_refusal_names_nobody_and_no_topic():
    assert not is_forbidden(REFUSAL)
    for word in ("Damian", "koordynacj", "pieni", "godzin", "budż"):
        assert word.lower() not in REFUSAL.lower()


def test_filter_has_no_false_positives_in_plan(plan):
    hits = []
    for section in ("epiki", "zadania", "podzadania", "decyzje", "pomysly"):
        for entry in plan.data[section]:
            for field in ("tytul", "opis"):
                for line in (entry.get(field) or "").split("\n"):
                    if is_forbidden(line):
                        hits.append(line)
    assert hits == []


# --- konfiguracja ------------------------------------------------------------------

def test_example_config_is_valid_after_filling():
    text = (ROOT / "config" / "config.example.yaml").read_text(encoding="utf-8")
    raw = yaml.safe_load(text)
    raw["jira"].update(site="https://x.atlassian.net", cloud_id="abc")
    cfg = Config.model_validate(raw)
    assert cfg.discord.guild_id is None and cfg.jira.token_expires is None
    assert cfg.coordinator == "Damian"
    assert cfg.mode == "shadow"


def test_config_requires_one_coordinator():
    raw = config_dict()
    raw["people"]["Bartek"]["role"] = "koordynacja"
    with pytest.raises(ValueError):
        Config.model_validate(raw)


def test_secrets_are_masked():
    from app.config import Secrets

    assert "sekret" not in repr(Secrets("sekret-jira", "sekret-discord"))


# --- wykrywanie schematu -------------------------------------------------------------

class DiscoveryJira:
    def __init__(self, statuses=None):
        self.statuses = statuses or [
            ("10008", "Pomysły", "new"), ("10004", "Do zrobienia", "new"), ("10005", "W toku", "indeterminate"),
            ("10007", "Zablokowane", "indeterminate"), ("10006", "Gotowe", "done"),
        ]

    def project(self, key):
        types = [("10006", "Epik", 1, False), ("10008", "Zadanie", 0, False), ("10007", "Podzadanie", -1, True),
                 ("10012", "Decyzja", 0, False), ("10013", "Pomysł", 0, False), ("10009", "Story", 0, False)]
        return {"id": "10001", "issueTypes": [
            {"id": i, "name": n, "hierarchyLevel": level, "subtask": sub} for i, n, level, sub in types]}

    def project_statuses(self, key):
        return [{"statuses": [{"id": i, "name": n, "statusCategory": {"key": c}} for i, n, c in self.statuses]}]

    def createmeta_fields(self, key, type_id):
        return [{"fieldId": "customfield_10015", "name": "Data rozpoczęcia"},
                {"fieldId": "customfield_10044", "name": "Wsparcie"}, {"fieldId": "duedate", "name": "Termin"}]

    def link_types(self):
        return [{"name": "Blocks"}, {"name": "Relates"}]


def test_discovery_by_names_and_categories(cfg):
    schema = discover(DiscoveryJira(), cfg)
    assert schema.types == {"epic": "10006", "task": "10008", "subtask": "10007", "decision": "10012", "idea": "10013"}
    assert schema.statuses == {"ideas": "10008", "todo": "10004", "in_progress": "10005", "blocked": "10007", "done": "10006"}
    assert schema.field_start == "customfield_10015" and schema.field_support == "customfield_10044"
    assert schema.role_of("10007") == "blocked" and schema.kind_of("10009") == "other"


def test_discovery_reports_missing(cfg):
    statuses = [("1", "To Do", "new"), ("2", "Done", "done")]
    with pytest.raises(SchemaError) as error:
        discover(DiscoveryJira(statuses), cfg)
    assert "Pomysły" in str(error.value) and "Zablokowane" in str(error.value)
