"""Podgląd wiadomości bota dzień po dniu – nic nie jest wysyłane.

    python scripts/preview.py --od 01/12/2026 --dni 62
    python scripts/preview.py --od 01/12/2026 --dni 62 --bez-zmian       # nikt nie zmienia statusów
    python scripts/preview.py --zrodlo jira                              # dane z Jiry (wymaga tokenu)
    python scripts/preview.py --jezyk en                                 # wiadomości po angielsku (language: en)

Domyślnie dane z data/plan_seed.json i założenie, że zadania są zamykane w terminie.
Jednorazowe listy startowe: jak w bocie przy zaplanowanym `live_from` (pierwszy dzień roboczy od tej chwili; start
przed podglądem = list już nie ma), a bez `live_from` – pierwszego dnia roboczego (jak po /mdk-tryb live).
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from dataclasses import replace
from datetime import date, datetime, time, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.calendar_pl import WorkCalendar  # noqa: E402
from app.config import data_dir, load_config, load_secrets, parse_date_pl  # noqa: E402
from app.messages import fmt_date, split_message  # noqa: E402
from app.model import Item  # noqa: E402
from app.plan import Plan  # noqa: E402
from app.seed_items import plan_items, preview_config  # noqa: E402
from app.service import CHANNEL, Service  # noqa: E402
from app.store import Store  # noqa: E402


def assume_on_time(items: dict[str, Item], day: date) -> dict[str, Item]:
    """Zadania i decyzje po terminie uznajemy za zamknięte w terminie; trwające – „W toku”."""
    result = {}
    for key, item in items.items():
        if item.kind in ("task", "subtask", "decision") and not item.done:
            if item.due and item.due < day:
                item = replace(
                    item, status="done", status_changed=datetime.combine(item.due, time(12), item.created.tzinfo if item.created else None)
                )
            elif item.start and item.start <= day and item.status == "todo":
                item = replace(item, status="in_progress")
        result[key] = item
    return result


def build_service(source: str, language: str | None = None):
    cfg = load_config()
    if language:
        cfg = cfg.model_copy(update={"language": language})
    data = data_dir()
    plan_data = json.loads((data / "plan_seed.json").read_text(encoding="utf-8"))
    if source == "jira":
        from app.discovery import discover
        from app.jira_client import JiraClient

        client = JiraClient(cfg.jira.base_url, load_secrets().jira_token)
        service = Service(cfg, Plan(plan_data), Store(":memory:"), WorkCalendar(cfg.schedule.holidays_country), client=client, schema=discover(client, cfg))
        service.sync()
        return service, dict(service.items)
    fake = preview_config(cfg)
    items = plan_items(plan_data, fake)
    service = Service(fake, Plan(plan_data), Store(":memory:"), WorkCalendar(cfg.schedule.holidays_country), items=items)
    service.store.set_json("baseline_done", [k for k, i in items.items() if i.done or i.kind == "idea"])
    return service, items


def first_workday(service: Service, day: date) -> date:
    while not service.calendar.is_workday(day):
        day += timedelta(days=1)
    return day


def launch_plan(service: Service, start: date) -> tuple[date | None, bool, str]:
    """(dzień list startowych, czy przed nim tryb próbny, opis do nagłówka) – jak Jobs.go_live w bocie."""
    when = service.live_from()
    if when is None:
        day = first_workday(service, start)
        return day, False, f"listy startowe {fmt_date(day)} (jak po /mdk-tryb live)"
    planned = f"live_from {fmt_date(when.date())} {when:%H:%M}"
    day = when.date() + timedelta(days=1) if when.time() >= service.cfg.schedule.hours[1] else when.date()
    day = first_workday(service, day)
    if day < start:
        return None, False, f"listy startowe już wysłane ({planned})"
    return day, True, f"listy startowe {fmt_date(day)} ({planned}), wcześniej tryb próbny"


def run(
    start: date, days: int, *, source: str, on_time: bool, language: str | None = None
) -> tuple[list[str], Counter, int, str]:
    service, base = build_service(source, language)
    service.set_mode("live")
    launch_day, shadow_before, launch_note = launch_plan(service, start)
    lines: list[str] = []
    counts: Counter = Counter()
    longest = 0
    for offset in range(days):
        day = start + timedelta(days=offset)
        service.items = assume_on_time(base, day) if on_time else base
        service._now = lambda d=day: datetime.combine(d, time(9), service.tz)
        batch = []
        if day == launch_day:
            batch += service.launch(day)
            for out in batch:
                service.mark_delivered(out, day)
        batch += (
            service.overview(day) + service.daily(day) + service.brief(day)
            + service.summary(day, export=False) + service.token_reminder(day)
        )
        if not batch:
            continue
        shadow = " – tryb próbny: wszystko tylko do koordynacji" if shadow_before and day < launch_day else ""
        lines.append(f"\n## {fmt_date(day)} ({['pon', 'wt', 'śr', 'czw', 'pt', 'sob', 'ndz'][day.weekday()]}){shadow}")
        for out in batch:
            service.mark_delivered(out, day)
            target = "kanał" if out.to == CHANNEL else out.to
            counts[target] += 1
            longest = max(longest, len(split_message(out.text)))
            lines.append(f"\n### → {target}\n{out.text}")
    return lines, counts, longest, launch_note


def main() -> int:
    parser = argparse.ArgumentParser(description="Podgląd wiadomości Męczydupka")
    parser.add_argument("--od", default=None, help="DD/MM/RRRR (domyślnie dziś)")
    parser.add_argument("--dni", type=int, default=14)
    parser.add_argument("--zrodlo", choices=["plan", "jira"], default="plan")
    parser.add_argument("--bez-zmian", action="store_true", help="nikt nie zmienia statusów")
    parser.add_argument("--jezyk", choices=["pl", "en"], default=None, help="język bota (domyślnie z config)")
    parser.add_argument("--wyjscie", default=None, help="plik .md (domyślnie data/podglad_RRRR-MM-DD.md)")
    args = parser.parse_args()
    start = parse_date_pl(args.od) if args.od else date.today()
    lines, counts, longest, launch_note = run(
        start, args.dni, source=args.zrodlo, on_time=not args.bez_zmian, language=args.jezyk
    )
    assumption = "nikt nie zmienia statusów" if args.bez_zmian else "zadania zamykane w terminie"
    header = [
        f"# Podgląd wiadomości {fmt_date(start)} + {args.dni} dni",
        f"Źródło: {args.zrodlo}; założenie: {assumption}. Adresat w nagłówku. Nic nie wysłano.",
        f"Start: {launch_note}.",
        "Liczba wiadomości: " + (", ".join(f"{k}: {v}" for k, v in sorted(counts.items())) or "0"),
        f"Najdłuższa wiadomość w częściach Discorda (po 2000 znaków): {longest}",
    ]
    target = Path(args.wyjscie) if args.wyjscie else data_dir() / f"podglad_{start.isoformat()}.md"
    target.write_text("\n".join(header + lines) + "\n", encoding="utf-8")
    print("\n".join(header))
    print(f"Zapisano: {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
