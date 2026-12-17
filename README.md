# Męczydupek (AssPainer) – bot terminów zespołu (Jira Cloud + Discord)

Bot na Discordzie, który pilnuje terminów zadań zespołu prowadzonych w Jirze Cloud: przypomina o zadaniach
i sprawach do ustalenia, przed cotygodniowym spotkaniem wrzuca brief, w piątek robi podsumowanie, zbiera
pomysły i dodaje zadania na prośbę zespołu. Na pytania o projekt odpowiada lokalnym modelem AI (Ollama) –
dane projektu nie trafiają do zewnętrznych usług AI.

Bot działa 24/7 u małego zespołu projektowego na serwerze z GPU (Docker w WSL2). To repozytorium jest jego
publiczną wersją: imiona, nazwy i plan w `data/plan_seed.json` są fikcyjne, sekrety i identyfikatory usunięte.

> **In English.** Męczydupek (English name: **AssPainer**) is a Discord bot that keeps a small project team on schedule with tasks tracked
> in Jira Cloud: deadline reminders with escalation to area leads, a brief before the weekly team meeting,
> a Friday summary, idea collection and slash commands that write changes straight to Jira (REST API v3,
> Atlassian service account). Questions about the project are answered by a local LLM (Ollama, Bielik 11B
> with bge-m3 retrieval over Jira and team documents, streamed to Discord while it is written) – no project
> data leaves the server. A plan-to-Jira import tool supports dry runs and drift checks. Built with
> Python 3.12, discord.py, httpx, pydantic, APScheduler, SQLite and Docker Compose; the pytest suite runs
> without Jira or Discord. The bot, its messages and docs are in Polish. Names and the plan in
> `data/plan_seed.json` are fictional. License: MIT.

## Co umie

- **Terminy i przypomnienia** – przypomnienia przed startem i terminem zadania (dni robocze z polskim
  kalendarzem świąt), eskalacja zaległości do lidera obszaru wg prefiksu ID zadania, brief na kanale przed
  spotkaniem zespołu, podsumowanie tygodnia, raport zmian w planie dla koordynacji. Wszystko ustawiane
  w `config/config.yaml`.
- **Komendy na Discordzie** – `/moje`, `/zadanie`, `/wtoku`, `/zrobione`, `/blokada`, `/odblokuj`, `/przesun`,
  `/pomysl`, `/dodaj`, `/akceptuj`, `/ustalenia`, `/ustalone`, `/podsumowanie`, `/urlop`, `/plan`, `/pomoc`
  oraz administracyjne `/mdk-status`, `/mdk-sync`, `/mdk-podglad`, `/mdk-oglos`, `/mdk-tryb`, `/mdk-reindeks`.
  Zmiany z komend trafiają od razu do Jiry (REST API v3, konto usługowe Atlassian).
- **Asystent AI lokalnie** – `/zapytaj` i `/podpowiedz`: wyszukiwanie w zadaniach z Jiry i dokumentach zespołu
  (embeddingi `bge-m3`), odpowiedź modelu Bielik 11B przez Ollamę, pokazywana na Discordzie w trakcie pisania.
  Gdy model nie jest w pamięci GPU, bot od razu o tym informuje; po 20 minutach bez pytań model zwalnia kartę.
- **Pilnowanie zakresu** – wiadomości i odpowiedzi AI przechodzą przez filtr treści: bot zajmuje się tylko
  zadaniami i terminami.
- **Plan → Jira** – `tools/jira_seed.py` zakłada w Jirze epiki, zadania, podzadania, decyzje, pomysły i powiązania
  („blokuje”, „powiązane”) z pliku JSON; tryby `--dry-run`, `--aktualizuj`, `--sprawdz` (różnice plan ↔ Jira)
  i `--przejmij` (element założony ręcznie staje się pozycją planu). Masowe zmiany bez e-maili z Jiry.
- **Tryb próbny** – `shadow` (wszystko tylko do koordynacji) i `live`; podgląd wiadomości na wybrane dni bez
  wysyłania (`scripts/preview.py`).

## Stos

Python 3.12 · discord.py · httpx · pydantic · APScheduler · SQLite · holidays · openpyxl · Docker Compose ·
Ollama (opcjonalnie, profil `ai`) · pytest.

## Struktura

| Katalog | Zawartość |
|---|---|
| `app/` | bot: klient Jiry, reguły przypomnień, harmonogram, wiadomości, komendy Discorda, magazyn SQLite |
| `app/ai/` | klient Ollamy (strumień, `keep_alive`), indeks dokumentów i Jiry, asystent |
| `tools/` | import i aktualizacja planu w Jirze, etykiety |
| `scripts/` | podgląd wiadomości, próbki, paczka wdrożeniowa, okienko do zapisu tokenów |
| `tests/` | testy na atrapach Jiry i Discorda (bez sieci) |
| `deploy/` | instalacja: WSL2 na Windows albo Linux, autostart |
| `docs/` | struktura w Jirze, import planu, specyfikacja bota, Discord, instrukcje dla zespołu i administratora |

## Uruchomienie

1. `config/config.example.yaml` → `config/config.yaml`: strona Jiry i cloudId, serwer i kanał Discorda,
   osoby (accountId z Jiry, ID z Discorda), liderzy obszarów.
2. `.env.example` → `.env`: `JIRA_TOKEN` (konto usługowe Atlassian) i `DISCORD_TOKEN`.
3. `docker compose up -d --build` – sam bot; z AI: `docker compose --profile ai up -d --build`.

Szczegóły: `docs/` i `RUNBOOK.md` (obsługa na serwerze).

## Testy i podgląd

```
pip install -r requirements-dev.txt
python -m pytest
python scripts/preview.py --od 01/12/2026 --dni 14
```

Testy i podgląd działają na przykładowym planie z `data/plan_seed.json` – bez Jiry i bez Discorda.

## Licencja

MIT – zob. [LICENSE](LICENSE).
