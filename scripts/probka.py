"""Przykładowe wiadomości bota (z danych z Jiry) na DM koordynacji – do oceny podglądu.

    python scripts/probka.py            # tylko pokazuje, nic nie wysyła
    python scripts/probka.py --wyslij   # DM wyłącznie do koordynacji

Nic nie trafia na kanał ani do zespołu; stan bota się nie zmienia. Daty są symulowane.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import discord  # noqa: E402

from app.calendar_pl import WorkCalendar  # noqa: E402
from app.config import data_dir, load_config, load_secrets  # noqa: E402
from app.discovery import discover  # noqa: E402
from app.jira_client import JiraClient  # noqa: E402
from app.messages import fmt_date, split_message  # noqa: E402
from app.plan import Plan  # noqa: E402
from app.service import CHANNEL, Service, sanitize  # noqa: E402
from app.store import Store  # noqa: E402


def samples(service: Service) -> list[str]:
    """Przegląd poniedziałkowy, przypominajka przed terminem, po terminie i piątkowy raport."""
    coordinator = service.people.coordinator

    def first(batch, wanted: str) -> str:
        return next(out.text for out in batch if out.to == wanted)

    member = next(n for n in ("Michał", *service.people.team()) if n in service.cfg.people)
    chosen = [
        ("poniedziałek na kanale bota", date(2026, 12, 7), lambda d: first(service.overview(d), CHANNEL)),
        (f"wiadomość prywatna w dniu terminu (adresat: {member})", date(2026, 12, 31), lambda d: first(service.daily(d), member)),
        (f"wiadomość prywatna po terminie (adresat: {member})", date(2027, 1, 7), lambda d: first(service.daily(d), member)),
        ("piątkowy raport, który dostaniesz", date(2026, 12, 4), lambda d: first(service.summary(d, export=False), coordinator)),
    ]
    texts = [
        "Przykłady wiadomości Męczydupka do oceny. Daty są symulowane (zakładają, że nic nie zmienia się w Jirze). "
        "Nic nie poszło do zespołu ani na kanał."
    ]
    built = []
    for title, day, build in chosen:
        try:
            built.append((title, day, build(day)))
        except StopIteration:  # np. przegląd poniedziałkowy wyłączony w config – nie ma czego pokazać
            continue
    for number, (title, day, text) in enumerate(built, start=1):
        texts.append(f"__Przykład {number}/{len(built)}: {title}, {fmt_date(day)}__\n{sanitize(text)}")
    return texts


async def send(token: str, user_id: int, texts: list[str]) -> int:
    client = discord.Client(intents=discord.Intents.none())
    await client.login(token)  # samo REST – bez łączenia bota i rejestrowania komend
    sent = 0
    try:
        user = await client.fetch_user(user_id)
        for text in texts:
            for chunk in split_message(text):
                await user.send(chunk, suppress_embeds=True)
                sent += 1
    finally:
        await client.close()
    return sent


def main() -> int:
    parser = argparse.ArgumentParser(description="Przykładowe wiadomości na DM koordynacji")
    parser.add_argument("--wyslij", action="store_true")
    parser.add_argument("--plik", help="zapisz podgląd do pliku zamiast na ekran")
    args = parser.parse_args()
    cfg = load_config()
    secrets = load_secrets()
    client = JiraClient(cfg.jira.base_url, secrets.jira_token)
    service = Service(
        cfg, Plan.load(data_dir() / "plan_seed.json"), Store(":memory:"), WorkCalendar(),
        client=client, schema=discover(client, cfg),
    )
    service.sync()
    service.set_mode("live")  # tylko w pamięci: wiadomości z prawdziwymi adresatami
    texts = samples(service)
    client.close()
    if args.plik:
        Path(args.plik).write_text("\n\n".join(texts), encoding="utf-8")
    elif not args.wyslij:
        print("\n\n".join(texts))
    if args.wyslij:
        user_id = cfg.people[cfg.coordinator].discord_id
        count = asyncio.run(send(secrets.discord_token, user_id, texts))
        print(f"Wysłano wiadomości: {count} (tylko na DM koordynacji)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
