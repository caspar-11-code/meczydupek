import re
from dataclasses import replace
from datetime import date, timedelta

import pytest

from app.messages import plural, split_message, workdays
from app.rules import Digest
from app.service import CHANNEL

from conftest import by_id, fixed


def D(value: str) -> date:
    day, month, year = (int(x) for x in value.split("/"))
    return date(year, month, day)


@pytest.mark.parametrize(
    "day,is_work",
    [
        ("24/12/2026", False), ("25/12/2026", False), ("01/01/2027", False), ("06/01/2027", False),
        ("29/03/2027", False), ("27/05/2027", False), ("03/05/2027", False), ("11/11/2026", False),
        ("28/11/2026", False), ("30/11/2026", True), ("23/12/2026", True),
    ],
)
def test_polish_workdays(work, day, is_work):
    assert work.is_workday(D(day)) is is_work


def test_shifting(work):
    assert work.on_or_before(D("24/12/2026")) == D("23/12/2026")
    assert work.next_workday(D("31/12/2026")) == D("04/01/2027")
    assert work.prev_workday(D("31/12/2026"), 2) == D("29/12/2026")
    assert work.workdays_between(D("31/12/2026"), D("07/01/2027")) == 3
    assert work.first_workday_of_month(2027, 1) == D("04/01/2027")
    assert work.is_last_workday_of_week(D("31/12/2026"))  # 01/01 to święto


def refs(bucket):
    return [r.item.ref for r in bucket]


def test_before_due_reminders(service):
    rules = service.rules
    days = rules.due_reminder_days(D("31/12/2026"))
    # 7 dni przed = 24/12 (święto) → 23/12; 2 dni robocze → 29/12; w dniu terminu
    assert days == {D("23/12/2026"), D("29/12/2026"), D("31/12/2026")}
    digest = rules.digests(D("31/12/2026"), service.items)
    assert "R1-01" in refs(digest["Michał"].due)
    assert "R1-02" not in refs(digest["Bartek"].due)


def test_start_reminder(service):
    item = by_id(service.items, "R1-07")
    start_days = service.rules.start_reminder_days(item.start)
    assert all(service.calendar.is_workday(d) and d < item.start for d in start_days)
    day = start_days.pop()
    digest = service.rules.digests(day, service.items)
    responsible = service.people.responsible(item, service.items)[0]
    assert "R1-07" in refs(digest[responsible].starting)


def test_overdue_levels_and_escalation(service):
    rules = service.rules
    day1 = rules.digests(D("04/01/2027"), service.items)["Michał"]
    entry = next(r for r in day1.overdue if r.item.ref == "R1-01")
    assert (entry.level, entry.days_overdue) == (1, 1)
    day3 = next(r for r in rules.digests(D("07/01/2027"), service.items)["Michał"].overdue if r.item.ref == "R1-01")
    assert (day3.level, day3.days_overdue) == (2, 3)
    escalations = [e for e in rules.escalations(D("07/01/2027"), service.items) if e.item.ref == "R1-01"]
    assert [(e.kind, e.target) for e in escalations] == [("leader", "Bartek")]
    def day7():
        return [(e.kind, e.target) for e in rules.escalations(D("13/01/2027"), service.items) if e.item.ref == "R1-01"]

    assert ("coordinator", "Damian") not in day7()  # koordynacja bez przypomnień
    service.cfg.coordinator_messages.reminders = True
    assert ("coordinator", "Damian") in day7()


def test_blocked_goes_to_leader(service):
    item = by_id(service.items, "R1-01")
    service.items[item.key] = replace(item, status="blocked")
    day = D("07/01/2027")
    michał = service.rules.digests(day, service.items).get("Michał")
    assert michał is None or "R1-01" not in refs(michał.overdue)

    def targets():
        return sorted(e.target for e in service.rules.escalations(day, service.items) if e.item.ref == "R1-01")

    assert targets() == ["Bartek"]
    service.cfg.coordinator_messages.reminders = True
    assert targets() == ["Bartek", "Damian"]


def test_coordination_items_go_to_the_whole_team(service):
    u10 = by_id(service.items, "U10")  # sprawa całego zespołu (etykieta zespol, bez osoby przypisanej)
    digests = service.rules.digests(min(service.rules.decision_reminder_days(u10.due)), service.items)
    assert "Damian" not in digests
    for name in ("Bartek", "Michał", "Tomek", "Franek"):
        assert "U10" in refs(digests[name].decisions)


def test_coordinator_gets_only_reports(service):
    service.set_mode("live")
    start = D("01/12/2026")
    texts = [out.text for _, out in service.preview(start, 62) if out.to == "Damian"]
    assert texts and all(t.startswith("Raport dla koordynacji.") for t in texts)
    assert "Damian" not in {o.to for o in service.launch(start)}
    service.cfg.coordinator_messages.team_reports = False
    assert all(o.to != "Damian" for _, o in service.preview(start, 14))
    assert service.changes(start) == []


def test_quiet_task_is_reminded_exactly_once(service):
    """„Raporty” leżą w Jirze: bez przypomnień dla zespołu, jedno dla koordynacji."""
    service.set_mode("live")
    report = by_id(service.items, "ORG-05")
    assert not service.rules.open_task(report)
    for day in ("01/12/2026", "29/12/2026", "01/06/2027"):
        for out in service.daily(D(day)) + service.overview(D(day)):
            if out.to != "Damian":
                assert "ORG-05" not in out.text, (day, out.to)
    assert service.rules.one_time_day(report.due) == D("04/05/2027")  # 1–3 maja wolne
    assert service.one_time_reminders(D("30/04/2027")) == []
    first = service.one_time_reminders(D("04/05/2027"))
    assert [o.to for o in first] == ["Damian"] and "ORG-05" in first[0].text
    service.mark_delivered(first[0], D("04/05/2027"))
    for day in ("05/05/2027", "01/06/2027", "01/07/2027"):
        assert service.one_time_reminders(D(day)) == []
    service.set_mode("shadow")
    assert service.one_time_reminders(D("07/05/2027")) == []  # raz – w każdym trybie
    assert all("ORG-05" not in o.text for o in service.summary(D("02/07/2027"), export=False))


def test_reports_show_blocks_and_shift_requests(service):
    service.changes(D("01/12/2026"))  # stan wyjściowy
    item = by_id(service.items, "R1-01")
    service.items = {**service.items, item.key: replace(item, status="blocked", labels=item.labels + ["prosba-o-przesuniecie"])}
    text = service.changes(D("02/12/2026"))[0].text
    assert "Zablokowane: " in text and "Prośba o przesunięcie: " in text
    private = service.summary(D("04/12/2026"), export=False)[1].text
    assert "Prośby o przesunięcie" in private and "R1-01" in private


def test_weekend_has_no_messages(service):
    assert service.daily(D("02/01/2027")) == []
    assert service.rules.escalations(D("02/01/2027"), service.items) == []


def test_decision_reminders(service):
    rules = service.rules
    # Statusy ustawione tutaj: w planie zmieniają się razem z Jirą.
    by_id(service.items, "S5").status = "todo"
    by_id(service.items, "U3").status = "done"

    def decisions(day):
        return refs(rules.digests(D(day), service.items).get("Bartek", Digest("Bartek")).decisions)

    # S5 i U3: Bartek, termin 31/12/2026; zamknięta już nie przypomina
    assert "S5" in decisions("23/12/2026")
    assert "S5" in decisions("30/12/2026")
    assert "S5" not in decisions("28/12/2026")
    assert "S5" in decisions("04/01/2027")  # po terminie: w poniedziałek
    assert "S5" not in decisions("05/01/2027")
    assert "U3" not in decisions("23/12/2026")


def test_variant_hides_extension_tasks(service):
    pr = by_id(service.items, "PR-01")
    assert not service.rules.open_task(pr)
    service.cfg.variant = "przedluzenie"
    assert service.rules.open_task(pr)


def test_monthly_list_on_first_workday(service):
    digests = service.rules.digests(D("01/12/2026"), service.items)
    assert "R1-01" in refs(digests["Michał"].monthly)
    second = service.rules.digests(D("02/12/2026"), service.items)
    assert all(not d.monthly for d in second.values())


def test_one_digest_per_person_per_day(service):
    day = D("07/01/2027")
    batch = service.daily(day)
    assert len({o.to for o in batch}) == len(batch)
    for out in batch:
        service.mark_delivered(out, day)
    assert service.daily(day) == []


def test_escalation_sent_once(service):
    def leader_section(day):
        bartek = next((o for o in service.daily(day) if o.to == "Bartek"), None)
        if bartek is None or "**Info dla lidera:**" not in bartek.text:
            return ""
        return bartek.text.split("**Info dla lidera:**")[1].split("Gotowe?")[0]

    day = D("07/01/2027")
    assert "R1-01" in leader_section(day)
    for out in service.daily(day):
        service.mark_delivered(out, day)
    assert "R1-01" not in leader_section(D("08/01/2027"))


def test_vacation_pauses_reminders(service):
    service.store.add_vacation("Michał", D("28/12/2026"), D("15/01/2027"))
    assert all(o.to != "Michał" for o in service.daily(D("31/12/2026")))


def test_shadow_routes_everything_to_coordinator(service):
    batch = service.daily(D("31/12/2026"))
    assert batch
    for out in batch:
        for recipient, text in service.route(out):
            assert recipient == "Damian" and text.startswith(f"[do: {out.to}] ")
    channel = service.overview(D("04/01/2027"))[0]
    assert service.route(channel)[0][1].startswith("[do: kanał] ")
    service.set_mode("live")
    assert service.route(channel)[0][0] == CHANNEL


EMOJI = re.compile("[\U0001F300-\U0001FAFF☀-➿]")


def test_two_months_of_messages_follow_rules(service):
    service.set_mode("live")
    start = D("01/12/2026")
    batch = service.preview(start, 62)
    assert batch
    for day, out in batch:
        assert service.calendar.is_workday(day)
        assert len(EMOJI.findall(out.text)) <= 1, out.text
        for chunk in split_message(out.text):
            assert len(chunk) <= 2000
        assert "pominięto" not in service.route(out)[0][1]
        if out.to == CHANNEL:
            assert "Damian" not in out.text, out.text


def test_preview_does_not_change_state(service):
    before = service.store.was_sent("shadow:digest:Michał:2026-12-31")
    service.preview(D("31/12/2026"), 3)
    assert service.store.was_sent("shadow:digest:Michał:2026-12-31") == before
    assert service.daily(D("31/12/2026"))


def test_overview_moves_from_holiday(service):
    # 06/01/2027 to środa – przegląd w poniedziałek 04/01 bez zmian, podsumowanie w piątek 08/01
    assert service.overview(D("04/01/2027"))
    assert not service.overview(D("05/01/2027"))
    assert service.summary(D("31/12/2026"), export=False)  # piątek 01/01 wolny → czwartek
    assert not service.summary(D("30/12/2026"), export=False)


def test_overview_text(service):
    text = service.overview(D("07/12/2026"))[0].text
    assert "Tydzień 07/12–11/12/2026" in text
    assert "R1-01" in text and "Po terminie:** 0" in text
    assert "Najbliższe kamienie" in text


def test_summary_and_baseline(service):
    service.cfg.exports.weekly_xlsx = False
    public, private = service.summary(D("04/12/2026"))[0].text, service.summary(D("04/12/2026"))[1].text
    assert "Zrobione:** –" in public  # ustalenia z importu nie są „zrobione w tym tygodniu”
    assert "Raport dla koordynacji" in private


def test_changes_report(service):
    day = D("01/12/2026")
    assert service.changes(day) == []  # pierwszy raz: stan wyjściowy
    item = by_id(service.items, "R1-02")
    service.items = {**service.items, item.key: replace(item, due=item.due + timedelta(days=31))}
    out = service.changes(D("02/12/2026"))[0]
    assert out.to == "Damian" and "R1-02" in out.text and "termin 30/04/2027 → 31/05/2027" in out.text
    service.mark_delivered(out, D("02/12/2026"))
    assert service.changes(D("03/12/2026")) == []
    assert "R1-02" in service.announcement()


def test_xlsx_export(service, tmp_path):
    from openpyxl import load_workbook

    path = service.reports.export_xlsx(tmp_path / "plan.xlsx", service.items)
    book = load_workbook(path)
    assert book.sheetnames == ["Zadania", "Decyzje"]
    header = [c.value for c in book["Zadania"][1]]
    assert header == ["ID", "Klucz", "Tytuł", "Epik", "Odpowiedzialny", "Wsparcie", "Start", "Termin", "Status"]
    assert book["Zadania"].max_row == 1 + 62 + 20


def test_token_reminder(service):
    service.cfg.jira.token_expires = D("31/12/2026")
    assert service.token_reminder(D("01/12/2026"))[0].to == "Damian"  # 30 dni przed
    assert not service.token_reminder(D("02/11/2026"))


def test_plural_forms():
    assert workdays(1) == "1 dzień roboczy"
    assert workdays(3) == "3 dni robocze"
    assert workdays(7) == "7 dni roboczych"
    assert plural(22, "a", "b", "c") == "b"
    assert plural(12, "a", "b", "c") == "c"


def test_launch_lists(service):
    day = D("01/12/2026")
    batch = service.launch(day)
    targets = {o.to for o in batch}
    assert {"Bartek", "Michał", "Tomek", "Franek"} <= targets
    assert all("termin –" not in o.text for o in batch)
    for out in batch:
        service.mark_delivered(out, day)
    assert not {o.to for o in service.daily(day)} & targets  # jedna wiadomość dziennie


def test_now_is_injected(service):
    service._now = fixed(D("15/02/2027"))
    assert service.today() == D("15/02/2027")
