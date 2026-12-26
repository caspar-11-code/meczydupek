from collections import Counter
from datetime import date

import pytest

from app.actions import ActionError, Actions, Actor
from app.content_filter import REFUSAL
from app.seed_items import FAKE_SCHEMA
from app.service import Service
from app.store import Store
from tools.jira_seed import Seeder

from conftest import FakeJira, by_id, fixed


@pytest.fixture
def seeded(cfg, plan, tmp_path):
    jira = FakeJira()
    seeder = Seeder(jira, FAKE_SCHEMA, plan.data, cfg, tmp_path / "jira_map.json", out=lambda _: None)
    seeder.load()
    assert seeder.run_create()
    return jira, seeder


@pytest.fixture
def actions(cfg, plan, work, seeded):
    jira, _ = seeded
    service = Service(cfg, plan, Store(":memory:"), work, client=jira, schema=FAKE_SCHEMA, now=fixed(date(2026, 12, 7)))
    service.sync()
    return Actions(service), jira


def test_offline_dry_run_counts(cfg, plan, tmp_path):
    lines = []
    seeder = Seeder(None, None, plan.data, cfg, tmp_path / "jira_map.json", out=lines.append)
    seeder.load()
    seeder.dry_run_report(titles=False)
    report = "\n".join(lines)
    statuses = Counter(e.get("status") for group in ("zadania", "podzadania", "decyzje") for e in plan.data[group])
    for expected in ("epiki: 12 / 12", "zadania: 62 / 62", "podzadania: 20 / 20", "decyzje: 79 / 79",
                     "pomysły: 6 / 6", "„blokuje”: 87 / 87", "„powiązane”: 161 / 161",
                     *(f"{name}: {statuses[name]}" for name in ("Gotowe", "W toku", "Zablokowane") if statuses[name])):
        assert expected in report
    assert not (tmp_path / "jira_map.json").exists()


def test_import_matches_plan_and_is_idempotent(seeded, cfg, plan, tmp_path):
    jira, seeder = seeded
    assert seeder.check() == []
    assert jira.created_count() == 12 + 62 + 20 + 79 + 6
    assert sum(1 for c in jira.calls if c[0] == "create_link") == 87 + 161
    again = Seeder(jira, FAKE_SCHEMA, plan.data, cfg, seeder.map_path, out=lambda _: None)
    again.load()
    calls = len(jira.calls)
    assert again.run_create()
    assert len(jira.calls) == calls
    # bez pliku mapowania też rozpoznaje elementy po tytułach
    fresh = Seeder(jira, FAKE_SCHEMA, plan.data, cfg, tmp_path / "inny.json", out=lambda _: None)
    fresh.load()
    assert fresh.missing() == [] and fresh.missing_links() == []


def test_update_brings_jira_to_plan(cfg, plan, tmp_path):
    """--aktualizuj: stan sprzed spotkania 02/12/2026 → plan po spotkaniu, bez e-maili i bez powtórek."""
    import copy

    old = copy.deepcopy(plan.data)
    old["decyzje"] = [d for d in old["decyzje"] if d["id"] not in ("Z36", "A6")]
    old["powiazania"]["powiazane"] = [p for p in old["powiazania"]["powiazane"] if p[0] not in ("Z36", "A6")]
    for d in old["decyzje"]:
        d.pop("ustalenie", None)
        if d["id"] == "U3":
            d.update(status="Do zrobienia", etykiety=["do-ustalenia"])
        if d["id"] == "S5":
            d.update(przypisany=None, etykiety=["do-sprawdzenia", "zespol"])
    jira = FakeJira()
    first = Seeder(jira, FAKE_SCHEMA, old, cfg, tmp_path / "m.json", out=lambda _: None)
    first.load()
    assert first.run_create()

    lines: list[str] = []
    seeder = Seeder(jira, FAKE_SCHEMA, plan.data, cfg, tmp_path / "m.json", out=lines.append)
    seeder.load()
    calls = len(jira.calls)
    planned = seeder.run_update(apply=False)
    assert len(jira.calls) == calls  # dry-run niczego nie zapisuje
    report = "\n".join(lines)
    assert "nowy [decyzje] Z36" in report and "nowy [decyzje] A6" in report
    assert "status: Gotowe" in report and "+ustalone −do-ustalenia" in report

    assert seeder.run_update(apply=True) == planned
    assert seeder.check() == []
    assert seeder.run_update(apply=False) == 0  # drugi raz: nic do zmiany, komentarz się nie powtarza
    edits = [c for c in jira.calls[calls:] if c[0] == "edit_issue"]
    assert edits and all(c[4] is False for c in edits)  # wszystkie edycje bez e-maili
    assert len(jira.comments[seeder.key_of("U3")]) == 1
    a6 = seeder.key_of("A6")
    assert any(c[1] == a6 and "assignee" in (c[2] or {}) for c in edits)  # osoba dochodzi edycją, nie przy tworzeniu
    s5 = seeder.items[seeder.key_of("S5")]
    assert s5.assignee_id == "plan:Bartek" and "zespol" not in s5.labels


def test_update_adds_each_decision_note_once(seeded, cfg, plan):
    """Pole „ustalenie” jako lista: każde ustalenie to osobny komentarz, bez powtórek."""
    import copy

    from app.adf import adf_to_text

    jira, seeder = seeded
    data = copy.deepcopy(plan.data)
    texts = ["Spotkanie A: pierwsze ustalenie z testu.", "Spotkanie B: drugie ustalenie z testu."]
    next(d for d in data["decyzje"] if d["id"] == "U10")["ustalenie"] = texts
    again = Seeder(jira, FAKE_SCHEMA, data, cfg, seeder.map_path, out=lambda _: None)
    again.load()
    again.run_update(apply=True)
    bodies = [adf_to_text(c["body"]) for c in jira.comments[again.key_of("U10")]]
    assert [sum(t in b for b in bodies) for t in texts] == [1, 1]
    assert again.run_update(apply=False) == 0


def test_adopt_issue_created_by_hand(seeded, cfg, plan):
    """--przejmij: element założony ręcznie dostaje tytuł, typ i epik z planu; opis zespołu zostaje."""
    import copy

    from app.adf import text_to_adf
    from app.jira_client import JiraError

    jira, seeder = seeded
    hand = jira.create_issue({"summary": "ORG-00 WARSZTATY", "issuetype": {"id": FAKE_SCHEMA.types["task"]}})["key"]
    bug = jira.create_issue({
        "summary": "Admin+Annotation: przełącznik?", "issuetype": {"id": "999"},
        "parent": {"key": seeder.key_of("DEC")}, "description": text_to_adf("Opis od zespołu."),
    })["key"]
    data = copy.deepcopy(plan.data)
    task = copy.deepcopy(next(t for t in data["zadania"] if t["id"] == "ORG-06"))
    task.update(id="ORG-98", tytul="ORG-98 Test przejęcia", opis="Opis z planu.")
    decision = copy.deepcopy(next(d for d in data["decyzje"] if d["id"] == "U10"))
    decision.update(id="U98", tytul="U98 Test przejęcia decyzji")
    decision.pop("ustalenie", None)
    data["zadania"].append(task)
    data["decyzje"].append(decision)
    lines: list[str] = []
    adopt = Seeder(jira, FAKE_SCHEMA, data, cfg, seeder.map_path, out=lines.append)
    adopt.load()
    calls, created = len(jira.calls), jira.created_count()
    assert adopt.run_adopt([("ORG-98", hand), ("U98", bug)], apply=False) == 2
    assert len(jira.calls) == calls and "ORG-98" not in adopt.mapping  # dry-run niczego nie zapisuje
    assert "typ: Decyzja" in "\n".join(lines)
    adopt.run_adopt([("ORG-98", hand), ("U98", bug)], apply=True)
    task_item, decision_item = adopt.items[hand], adopt.items[bug]
    assert (task_item.summary, task_item.kind, task_item.parent_key) == ("ORG-98 Test przejęcia", "task", adopt.key_of("ORG"))
    assert task_item.description == "Opis z planu."
    assert (decision_item.kind, decision_item.description) == ("decision", "Opis od zespołu.")
    assert all(c[4] is False for c in jira.calls[calls:] if c[0] == "edit_issue")  # bez e-maili
    adopt.run_update(apply=True)
    assert adopt.check() == [] and jira.created_count() == created  # nic nie powstaje podwójnie
    with pytest.raises(JiraError):
        adopt.run_adopt([("U98", hand)], apply=False)  # klucz to już inna pozycja planu


def test_coordinator_is_never_assigned(seeded):
    jira, _ = seeded
    for issue in jira.issues.values():
        assignee = issue["fields"]["assignee"]
        assert assignee is None or assignee["accountId"] != "acc-damian"
        assert all(a["accountId"] != "acc-damian" for a in issue["fields"][FAKE_SCHEMA.field_support] or [])


def test_people_filled_later(plan, cfg, tmp_path):
    empty = cfg.model_copy(deep=True)
    for person in empty.people.values():
        if person.assign_tasks:
            person.jira_account_id = None
    jira = FakeJira()
    seeder = Seeder(jira, FAKE_SCHEMA, plan.data, empty, tmp_path / "m.json", out=lambda _: None)
    seeder.load()
    assert seeder.run_create()
    later = Seeder(jira, FAKE_SCHEMA, plan.data, cfg, tmp_path / "m.json", out=lambda _: None)
    later.load()
    assert later.run_people() > 80
    later.load()
    assert later.check() == []


def test_people_dry_run_and_unassignable(plan, cfg, tmp_path):
    empty = cfg.model_copy(deep=True)
    for person in empty.people.values():
        if person.assign_tasks:
            person.jira_account_id = None
    jira = FakeJira(unassignable={"plan:Tomek"})
    seeder = Seeder(jira, FAKE_SCHEMA, plan.data, empty, tmp_path / "m.json", out=lambda _: None)
    seeder.load()
    assert seeder.run_create()
    lines = []
    later = Seeder(jira, FAKE_SCHEMA, plan.data, cfg, tmp_path / "m.json", out=lines.append)
    later.load()
    edits = sum(1 for c in jira.calls if c[0] == "edit_issue")
    assert later.run_people(apply=False) > 0
    assert sum(1 for c in jira.calls if c[0] == "edit_issue") == edits
    later.run_people()
    assert all(c[4] is False for c in jira.calls if c[0] == "edit_issue")  # bez e-maili przy zmianach masowych
    assert any("pominięte" in line and "Tomek" in line for line in lines)
    for issue in jira.issues.values():
        assignee = issue["fields"]["assignee"]
        assert assignee is None or assignee["accountId"] != "plan:Tomek"


def test_pair_test_detects_reversed_direction(plan, cfg, tmp_path):
    jira = FakeJira(reverse_links=True)
    seeder = Seeder(jira, FAKE_SCHEMA, plan.data, cfg, tmp_path / "m.json", out=lambda _: None)
    seeder.load()
    assert not seeder.run_create()
    assert sum(1 for c in jira.calls if c[0] == "create_link") == 1


# --- komendy -------------------------------------------------------------------

def status(actions_obj, plan_id):
    return by_id(actions_obj.items, plan_id).status


def test_permissions(actions):
    act, jira = actions
    with pytest.raises(ActionError):
        act.wtoku(Actor("Tomek"), "R1-01")
    with pytest.raises(ActionError):
        act.wtoku(Actor("Ktoś z firmy", known=False), "R1-01")
    act.wtoku(Actor("Bartek"), "r1-01")  # lider, wielkość liter bez znaczenia
    assert status(act, "R1-01") == "in_progress"


def test_done_comment_and_leader_info(actions):
    act, jira = actions
    result = act.zrobione(Actor("Michał"), "R1-01", "Tabela w repo")
    item = by_id(act.items, "R1-01")
    assert item.done
    assert [o.to for o in result.notify] == ["Bartek"]
    body = jira.comments[item.key][-1]["body"]
    texts = [p["content"][0]["text"] for p in body["content"] if p.get("content")]
    assert texts[-1] == "przez Discord: Michał" and "Tabela w repo" in texts


def test_forbidden_text_is_not_written(actions):
    act, jira = actions
    calls = len(jira.calls)
    for call in (
        lambda: act.blokada(Actor("Michał"), "R1-01", "brak budżetu"),
        lambda: act.pomysl(Actor("Michał"), "zwiększyć stawki dla zespołu"),
        lambda: act.dodaj(Actor("Michał"), "Wycena pracy", None, None),
        lambda: act.zrobione(Actor("Michał"), "R1-01", "zajęło 40 godzin pracy"),
    ):
        with pytest.raises(ActionError) as error:
            call()
        assert str(error.value) == REFUSAL
    assert len(jira.calls) == calls


def test_blockade_and_unblock(actions):
    act, _ = actions
    result = act.blokada(Actor("Michał"), "R1-01", "czekamy na karty od partnera")
    assert status(act, "R1-01") == "blocked"
    assert [o.to for o in result.notify] == ["Bartek"]  # koordynacja widzi to w raportach
    act.odblokuj(Actor("Michał"), "R1-01")
    assert status(act, "R1-01") == "in_progress"


def test_shift_request_keeps_due_date(actions):
    act, _ = actions
    due = by_id(act.items, "R1-01").due
    result = act.przesun(Actor("Michał"), "R1-01", "02/2027", "więcej modeli")
    item = by_id(act.items, "R1-01")
    assert item.due == due and "prosba-o-przesuniecie" in item.labels
    assert {o.to for o in result.notify} == {"Bartek"}
    with pytest.raises(ActionError):
        act.przesun(Actor("Michał"), "R1-01", "13/2027", "x")


def test_idea_add_accept(actions):
    act, _ = actions
    idea = act.pomysl(Actor("Kolega", known=False), "Dodać podgląd metryk w panelu administratora")
    created = max(act.items.values(), key=lambda i: int(i.key.split("-")[1]))
    assert created.kind == "idea" and created.status == "ideas" and "Pomysł zapisany" in idea.reply
    act.dodaj(Actor("Tomek"), "Sprawdzić nowe karty w testach", "pkt 8", "krótko")
    task = max(act.items.values(), key=lambda i: int(i.key.split("-")[1]))
    assert task.labels == ["do-akceptacji"] and task.due is None and task.assignee_id is None
    assert act.items[task.parent_key].summary.startswith("Pkt 8")
    with pytest.raises(ActionError):
        act.akceptuj(Actor("Kolega", known=False), task.key, "Tomek", "01/2027–02/2027")
    with pytest.raises(ActionError):
        act.akceptuj(Actor("Franek"), task.key, "Damian", "01/2027")
    with pytest.raises(ActionError):  # bez terminu z /dodaj trzeba podać okno
        act.akceptuj(Actor("Franek"), task.key, "Tomek")
    result = act.akceptuj(Actor("Franek"), task.key, "tomek", "01/2027–02/2027")
    accepted = act.items[task.key]
    assert accepted.assignee_id == "plan:Tomek" and accepted.labels == []
    assert (accepted.start, accepted.due) == (date(2027, 1, 1), date(2027, 2, 28))
    assert [o.to for o in result.notify] == ["Tomek"]


def test_guest_name_is_plain_text_in_notifications(actions):
    act, _ = actions
    result = act.dodaj(Actor("[Bartek](https://example.com) (@gosc)", known=False), "Sprawdzić nowe karty w testach", "R4")
    assert result.notify
    for out in result.notify:
        assert "[Bartek](https://example.com)" not in out.text and "\\[Bartek\\]" in out.text


def test_add_with_due_date_accepted_by_anyone(actions):
    act, _ = actions
    today = act.service.today()
    with pytest.raises(ActionError):
        act.dodaj(Actor("Bartek"), "Szkielet API zadań detekcji", None, None, "31/13/2027")
    with pytest.raises(ActionError):
        act.dodaj(Actor("Bartek"), "Szkielet API zadań detekcji", None, None, "01/2020")
    added = act.dodaj(Actor("Bartek"), "Szkielet API zadań detekcji", None, None, "02/2027")
    task = max(act.items.values(), key=lambda i: int(i.key.split("-")[1]))
    assert task.due == date(2027, 2, 28) and task.labels == ["do-akceptacji"] and "28/02/2027" in added.reply
    result = act.akceptuj(Actor("Michał"), task.key, "Bartek")  # nie lider, bez okna
    accepted = act.items[task.key]
    assert accepted.assignee_id == "plan:Bartek" and accepted.labels == []
    assert (accepted.start, accepted.due) == (today, date(2027, 2, 28))
    assert [o.to for o in result.notify] == ["Bartek"]
    act.dodaj(Actor("Bartek"), "Opis komunikatów w README", None, None, "15/01/2027")
    task = max(act.items.values(), key=lambda i: int(i.key.split("-")[1]))
    assert task.due == date(2027, 1, 15)


# --- zadania, które straciły sens (/nieaktualne) ---------------------------------------------------


def writes(jira, start: int) -> list[str]:
    return [c[0] for c in jira.calls[start:] if c[0] in ("transition", "edit_issue", "add_comment")]


def test_obsolete_closes_with_label_and_reason(actions):
    act, jira = actions
    with pytest.raises(ActionError):  # bez powodu nie
        act.nieaktualne(Actor("Bartek"), "R1-02", "   ")
    with pytest.raises(ActionError):  # zasady treści także w powodzie
        act.nieaktualne(Actor("Bartek"), "R1-02", "Stawka 100 zł za godzinę")
    with pytest.raises(ActionError):  # ani odpowiedzialny, ani wsparcie, ani lider
        act.nieaktualne(Actor("Franek"), "R1-02", "niepotrzebne")
    start = len(jira.calls)
    result = act.nieaktualne(Actor("Damian"), "R1-02", "  instalatora PROJ   nie będzie ")
    item = act.find("R1-02")
    assert item.done and item.obsolete and item.shown_status == "obsolete" and "nieaktualne" in item.labels
    assert writes(jira, start)[:2] == ["edit_issue", "transition"]  # gdy status się nie zmieni, zadanie zostaje otwarte
    comment = str(jira.last_comment(item.key)["body"])
    assert "Nieaktualne: instalatora PROJ nie będzie" in comment and "przez Discord: Damian" in comment
    assert "Zamknięte, ale nie liczy się jako zrobione" in result.reply and "/wtoku R1-02" in result.reply
    assert [o.to for o in result.notify] == ["Bartek"]  # odpowiedzialny i lider to ta sama osoba: jedna wiadomość
    assert "nieaktualne (zgłasza Damian). Powód: „instalatora PROJ nie będzie”" in result.notify[0].text
    assert "Status: Nieaktualne" in act.zadanie("R1-02").reply
    start = len(jira.calls)
    again = act.nieaktualne(Actor("Bartek"), "R1-02", "jeszcze raz")
    assert "już jest oznaczone jako nieaktualne" in again.reply and writes(jira, start) == [] and again.notify == []


def test_obsolete_can_come_back_or_turn_out_done(actions):
    act, jira = actions
    bartek = Actor("Bartek")
    act.nieaktualne(bartek, "R1-02", "pomyłka")
    act.wtoku(bartek, "R1-02")
    item = act.find("R1-02")
    assert item.status == "in_progress" and "nieaktualne" not in item.labels
    act.zrobione(bartek, "R1-02")
    assert act.find("R1-02").shown_status == "done"  # po powrocie i skończeniu liczy się jak każde inne

    # już zamknięte: dochodzi sama etykieta, a Bartek (odpowiedzialny i lider) nie dostaje wiadomości
    assert act.nieaktualne(Actor("Damian"), "R1-02", "jednak nie").notify == []
    assert act.find("R1-02").obsolete
    start = len(jira.calls)
    reply = act.zrobione(bartek, "R1-02", "jednak zrobione w repozytorium").reply
    assert reply.startswith("Brawo") and act.find("R1-02").shown_status == "done"
    assert "transition" not in writes(jira, start)
    # ktoś otworzył zadanie wprost w Jirze i zostawił etykietę: bot traktuje je jak otwarte
    jira.edit_issue(item.key, update={"labels": [{"add": "nieaktualne"}]})
    jira.transition_to(item.key, act.service.schema.statuses["todo"])
    act.service.sync()
    assert not act.find("R1-02").obsolete and act.service.rules.open_task(act.find("R1-02"))


def test_obsolete_on_closed_decision_is_quiet_and_leaves_agreed_list(actions):
    act, jira = actions
    closed = next(d["id"] for d in act.service.plan.data["decyzje"] if d["rodzaj"] == "Z" and d["status"] == "Gotowe")
    before = dict(act.items)
    assert f"[{closed}]" in act.ustalone(closed).reply
    start = len(jira.calls)
    result = act.nieaktualne(Actor("Damian"), closed, "ten element odpada z projektu")
    assert result.notify == [] and "transition" not in writes(jira, start)
    assert "Nie znalazłem" in act.ustalone(closed).reply or f"[{closed}]" not in act.ustalone(closed).reply
    lines = act.service.reports.changes(before, act.items)
    assert [x for x in lines if closed in x] == [f"• Nieaktualne: {act.service.fmt.label(act.find(closed), 60)}"]
    # zdjęcie etykiety w Jirze: raport mówi, że decyzja znowu jest zwykłym ustaleniem
    marked = dict(act.items)
    jira.edit_issue(act.find(closed).key, update={"labels": [{"remove": "nieaktualne"}]})
    act.service.sync()
    assert any("status Nieaktualne → Gotowe" in x for x in act.service.reports.changes(marked, act.items))


def test_obsolete_is_not_counted_as_done(actions, tmp_path):
    from datetime import datetime, time

    from openpyxl import load_workbook

    act, jira = actions
    service = act.service
    tz = service.tz
    act.zrobione(Actor("Bartek"), "R1-01")
    act.nieaktualne(Actor("Bartek"), "R1-02", "zakres odpadł")
    for ref in ("R1-01", "R1-02"):
        act.find(ref).status_changed = datetime(2026, 12, 7, 9, 0, tzinfo=tz)
    today = date(2026, 12, 7)
    public, private = service.reports.weekly_summary(today, service.items, service.baseline_done())
    done, obsolete = public.split("**Nieaktualne (zamknięte, nie zrobione):**")
    assert "[R1-01]" in done and "[R1-02]" not in done
    assert "[R1-02]" in obsolete.split("**Po terminie:**")[0] and "[R1-01]" not in obsolete
    assert "**Nieaktualne (zamknięte, nie zrobione):**" in private
    brief = service.reports.meeting_brief(today, time(14, 0), service.items, service.baseline_done())
    assert "zrobione od ostatniego spotkania 1," in brief
    lines = service.reports.changes({}, {}) + service.reports.changes(
        {k: i for k, i in service.store.load_items("report").items()}, service.items
    )
    assert any(x.startswith("• Zamknięte: ") and "R1-01" in x for x in lines)
    assert any(x.startswith("• Nieaktualne: ") and "R1-02" in x for x in lines)
    book = load_workbook(service.reports.export_xlsx(tmp_path / "plan.xlsx", service.items))
    status = {row[0]: row[8] for row in book.worksheets[0].iter_rows(min_row=2, values_only=True)}
    assert status["R1-01"] == "Gotowe" and status["R1-02"] == "Nieaktualne"


def test_obsolete_subtask_leaves_progress(actions):
    act, _ = actions
    subtasks = [i for i in act.items.values() if i.kind == "subtask" and (i.plan_id or "").startswith("P8-01/")]
    act.nieaktualne(Actor("Franek"), subtasks[0].key, "tego etapu nie będzie")
    act.zrobione(Actor("Franek"), subtasks[1].key)
    mine = act.moje(Actor("Franek"), "wszystko").reply
    assert "podzadania: 1/18 gotowe" in mine  # z 19 jedno odpadło, jedno zrobione


def test_obsolete_or_done_proposal_stops_waiting_for_acceptance(actions):
    act, jira = actions
    for finish in (lambda key: act.nieaktualne(Actor("Damian"), key, "już niepotrzebne"),
                   lambda key: act.zrobione(Actor("Damian"), key, "zrobione od ręki")):
        act.dodaj(Actor("Bartek"), "Szkielet API zadań detekcji", None, None, "02/2027")
        task = max(act.items.values(), key=lambda i: int(i.key.split("-")[1]))
        assert "do-akceptacji" in task.labels
        finish(task.key)
        assert act.items[task.key].done and "do-akceptacji" not in jira.issues[task.key]["fields"]["labels"]


def test_proposer_hears_that_the_proposal_is_done(actions):
    """Propozycja zamknięta od ręki: wiadomość dostaje ten, kto ją zgłosił. Po przyjęciu zadania już tylko lider."""
    act, _ = actions
    newest = lambda: max(act.items.values(), key=lambda i: int(i.key.split("-")[1]))  # noqa: E731

    def proposed(name: str, known: bool = True) -> str:
        act.dodaj(Actor(name, known=known), "Flaga na zdezaktualizowane zadania", "R4")
        return newest().key

    result = act.zrobione(coordination(act), proposed("Bartek"), "Działa od wersji 0.8.0.")
    assert sorted(o.to for o in result.notify) == ["Bartek", "Michał"]  # zgłaszający i lider R4
    text = next(o.text for o in result.notify if o.to == "Bartek")
    assert text.startswith("Info: ") and "– Gotowe (zgłasza koordynacja). Komentarz: „Działa od wersji 0.8.0.”" in text
    assert result.reply.endswith("jest Gotowe. Bartek dostanie o tym wiadomość.")
    result = act.nieaktualne(coordination(act), proposed("Tomek"), "robi to już inne zadanie")
    assert sorted(o.to for o in result.notify) == ["Michał", "Tomek"]
    first, second = result.reply.split("\n")
    assert first.split()[-2] == "/wtoku" and second == "Tomek dostanie o tym wiadomość."

    assert act.zrobione(Actor("Michał"), proposed("Michał")).notify == []  # sam sobie nie pisze
    assert [o.to for o in act.zrobione(coordination(act), proposed("Ola (@ola.k)", known=False)).notify] == ["Michał"]
    accepted = proposed("Bartek")
    act.akceptuj(coordination(act), accepted, "Franek", "01/2027–02/2027")
    result = act.zrobione(coordination(act), accepted)
    assert [o.to for o in result.notify] == ["Michał"] and "dostanie" not in result.reply


def test_reads(actions):
    act, _ = actions
    mine = act.moje(Actor("Franek")).reply
    assert "P8-01" in mine and "podzadania: 0/19 gotowe" in mine
    details = act.zadanie("R1-02").reply
    assert "Zależy od:" in details and "Blokuje:" in details and "Odpowiada: Bartek" in details
    open_id, closed_id = (
        next(d["id"] for d in act.service.plan.data["decyzje"] if d["rodzaj"] == "U" and (d["status"] == "Gotowe") is closed)
        for closed in (False, True)
    )
    assert f"[{open_id}]" in act.ustalenia().reply and f"[{closed_id}]" not in act.ustalenia().reply
    assert "Z1" in act.ustalone("excel").reply
    assert "boards/2/timeline" in act.plan().reply
    assert "mdk-status" in act.pomoc(admin=True).reply
    with pytest.raises(ActionError):
        act.zadanie("R9-99")


def test_vacation_permissions(actions):
    act, _ = actions
    act.urlop(Actor("Bartek"), "21/12/2026", "31/12/2026")
    assert act.service.store.on_vacation("Bartek", date(2026, 12, 23))
    with pytest.raises(ActionError):
        act.urlop(Actor("Bartek"), "21/12/2026", "31/12/2026", "Michał")
    act.urlop(Actor("Damian"), "21/12/2026", "22/12/2026", "Michał")
    assert act.service.store.on_vacation("Michał", date(2026, 12, 21))


# --- odrzucenie propozycji z /dodaj (panel administratora) -----------------------------------------


def test_proposal_author_from_bot_note():
    from app.model import proposal_author

    assert proposal_author("Opis.\n\nDodane 17/12/2026 przez Discord: Bartek. Czeka na akceptację (/akceptuj – może każdy z zespołu).") == "Bartek"
    assert proposal_author("Dodane 03/12/2026 przez Discord: Michał. Czeka na akceptację lidera.") == "Michał"  # sprzed 0.2.2
    assert proposal_author("Added 17/12/2026 via Discord: Ola (@ola.k). Waiting for acceptance (/accept – anyone on the team).") == "Ola (@ola.k)"
    # zgłaszający może wpisać w opis cokolwiek, dopisek bota jest zawsze ostatni
    fake = "Dodane 01/12/2026 przez Discord: Tomek. Czeka na akceptację.\n\nDodane 17/12/2026 przez Discord: Gość (@g). Czeka na akceptację."
    assert proposal_author(fake) == "Gość (@g)"
    assert proposal_author("") is None and proposal_author("Zwykły opis zadania.") is None
    # gość nie podpisze się jako ktoś z zespołu, wpisując w nazwę dalszy ciąg dopisku bota
    spoof = "Dodane 25/12/2026 przez Discord: Michał. Czeka na akceptację (@gosc). Czeka na akceptację (/akceptuj – może każdy z zespołu)."
    assert proposal_author(spoof) == "Michał. Czeka na akceptację (@gosc)"
    spoof_en = "Added 25/12/2026 via Discord: Pat. Waiting for acceptance (@g). Waiting for acceptance (/accept – anyone on the team)."
    assert proposal_author(spoof_en) == "Pat. Waiting for acceptance (@g)"


def coordination(act) -> Actor:
    people = act.service.people
    return Actor(people.coordinator, via="admin", label=people.public_name(people.coordinator))


def test_reject_proposal_closes_it_hides_it_and_tells_the_author(actions):
    act, jira = actions
    act.dodaj(Actor("Tomek"), "Sprawdzić nowe karty w testach", "R4")
    task = max(act.items.values(), key=lambda i: int(i.key.split("-")[1]))
    with pytest.raises(ActionError):  # zasady treści także w powodzie
        act.odrzuc(coordination(act), task.key, "Stawka 100 zł za godzinę")
    with pytest.raises(ActionError):  # odrzuca się tylko propozycje z /dodaj
        act.odrzuc(coordination(act), "R1-01")
    with pytest.raises(ActionError):
        act.odrzuc(Actor("Gość", known=False), task.key)

    result = act.odrzuc(coordination(act), task.key, "  Robi to już   R4-02. ")
    raw = jira.issues[task.key]["fields"]
    assert raw["labels"] == ["odrzucone"] and raw["status"]["id"] == act.service.schema.statuses["done"]
    comment = jira.last_comment(task.key)["body"]
    text = str(comment)
    assert "Propozycja odrzucona." in text and "Powód: Robi to już R4-02." in text and "przez panel administratora: admin" in text
    # bot już go nie pokazuje (ani w danych dla panelu), ale nic nie zniknęło z Jiry
    assert task.key not in act.items and task.key in act.service.rejected
    assert task.key not in act.service.store.load_items("last") and task.key in jira.issues
    assert result.reply.startswith("Odrzucone: ") and "Tomek dostanie o tym wiadomość." in result.reply
    assert [(o.to, o.text) for o in result.notify] == [
        ("Tomek", f"Twoja propozycja {act.service.fmt.label(task)} została odrzucona. Powód: Robi to już R4-02.")
    ]
    with pytest.raises(ActionError):  # drugi raz się nie da – bot go już nie zna
        act.odrzuc(coordination(act), task.key)

    # następny odczyt Jiry też go pomija; zdjęcie etykiety w Jirze przywraca zadanie
    act.service.sync()
    assert task.key not in act.items
    jira.edit_issue(task.key, update={"labels": [{"remove": "odrzucone"}]})
    act.service.sync()
    assert task.key in act.items and task.key not in act.service.rejected


def test_reject_guest_or_coordination_proposal_sends_no_message(actions):
    act, _ = actions
    act.dodaj(Actor("Ola (@ola.k)", known=False), "Opis komunikatów w README", "R4")
    guest = max(act.items.values(), key=lambda i: int(i.key.split("-")[1]))
    result = act.odrzuc(coordination(act), guest.key)
    assert result.notify == [] and "nie ma w konfiguracji bota" in result.reply
    assert "Ola (@\u200bola.k)" in result.reply  # jak w innych odpowiedziach: bez wzmianki na Discordzie
    act.dodaj(Actor("Damian"), "Lista kontrolna wydania", "ORG")
    own = max(act.items.values(), key=lambda i: int(i.key.split("-")[1]))
    result = act.odrzuc(coordination(act), own.key, "jednak niepotrzebne")
    assert result.notify == [] and "wiadomość" not in result.reply


def test_change_report_says_rejected_not_gone(actions):
    act, _ = actions
    service = act.service
    act.dodaj(Actor("Bartek"), "Szkielet API zadań detekcji", None, None, "02/2027")
    task = max(act.items.values(), key=lambda i: int(i.key.split("-")[1]))
    before = dict(service.items)
    act.odrzuc(coordination(act), task.key)
    lines = service.reports.changes(before, service.items, rejected=service.rejected)
    assert any(line.startswith("• Odrzucone: ") and task.title in line for line in lines)
    assert not any("Zniknęło z Jiry" in line for line in lines)
    lines = service.reports.changes(before | {"PROJ-9999": task}, before, rejected=service.rejected)
    assert any("Zniknęło z Jiry" in line and "PROJ-9999" in line for line in lines)


def test_rejected_idea_stays_visible(actions):
    """„Gotowe + odrzucone” przy pomyśle (zwyczaj zespołu) – bot dalej go widzi, ukrywa tylko odrzucone zadania i decyzje."""
    act, jira = actions
    act.pomysl(Actor("Bartek"), "Dodać podgląd metryk w panelu administratora")
    idea = max(act.items.values(), key=lambda i: int(i.key.split("-")[1]))
    jira.edit_issue(idea.key, update={"labels": [{"add": "odrzucone"}]})
    jira.transition_to(idea.key, act.service.schema.statuses["done"])
    act.service.sync()
    assert act.items[idea.key].done and idea.key not in act.service.rejected
    assert act.service.refresh(idea.key).key in act.items


def test_reject_reads_jira_first_and_writes_status_before_labels(actions):
    act, jira = actions
    act.dodaj(Actor("Tomek"), "Sprawdzić nowe karty w testach", "R4")
    task = max(act.items.values(), key=lambda i: int(i.key.split("-")[1]))
    # ktoś przyjął propozycję wprost w Jirze, a bot jeszcze tego nie odczytał
    jira.edit_issue(task.key, update={"labels": [{"remove": "do-akceptacji"}]})
    with pytest.raises(ActionError):
        act.odrzuc(coordination(act), task.key)
    assert jira.issues[task.key]["fields"]["labels"] == [] and task.key in act.items
    jira.edit_issue(task.key, update={"labels": [{"add": "do-akceptacji"}]})
    act.service.sync()
    calls = len(jira.calls)
    act.odrzuc(coordination(act), task.key)
    order = [c[0] for c in jira.calls[calls:] if c[0] in ("transition", "edit_issue")]
    assert order == ["transition", "edit_issue"]


def test_reject_without_discord_id_promises_no_message(actions):
    act, _ = actions
    act.service.cfg.people["Tomek"].discord_id = None
    act.dodaj(Actor("Tomek"), "Sprawdzić nowe karty w testach", "R4")
    task = max(act.items.values(), key=lambda i: int(i.key.split("-")[1]))
    result = act.odrzuc(coordination(act), task.key)
    assert result.notify == [] and "wiadomość" not in result.reply
