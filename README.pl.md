# Męczydupek (AssPainer): bot terminów i baza wiedzy zespołu (Jira Cloud + Discord)

[![Licencja: PolyForm Noncommercial 1.0.0](https://img.shields.io/badge/licencja-PolyForm%20Noncommercial%201.0.0-8b7dff.svg)](LICENSE)
[![Testy](https://github.com/caspar-11-code/meczydupek/actions/workflows/tests.yml/badge.svg)](https://github.com/caspar-11-code/meczydupek/actions/workflows/tests.yml)

[![Demo Męczydupka na żywo: panel administratora na komputerze i telefonie. Kliknij, żeby otworzyć.](docs/img/demo-pl.jpg)](https://gamestheory.org/meczydupek/demo/)

<p align="center">
  <a href="https://gamestheory.org/meczydupek/demo/"><img src="https://img.shields.io/badge/%E2%96%B6%20DEMO%20NA%20%C5%BBYWO-wypr%C3%B3buj%20w%20przegl%C4%85darce-8b7dff?style=for-the-badge&labelColor=5b48e8" alt="Demo na żywo: wypróbuj w przeglądarce" height="42"></a>
  <a href="https://gamestheory.org/meczydupek/"><img src="https://img.shields.io/badge/STRONA%20PRODUKTU-gamestheory.org-f0a843?style=for-the-badge&labelColor=3a2a10" alt="Strona produktu na gamestheory.org" height="42"></a>
</p>

<p align="center"><b>
  <a href="QUICKSTART.pl.md">Szybki start</a> · <a href="docs/README.md">Dokumentacja</a> · <a href="RUNBOOK.pl.md">RUNBOOK (PL)</a> · <a href="README.md">English</a>
</b></p>

Bot na Discordzie, który pilnuje terminów zadań zespołu prowadzonych w Jirze Cloud: przypomina o zadaniach i sprawach
do ustalenia, przed cotygodniowym spotkaniem wrzuca brief, w piątek robi podsumowanie, zbiera pomysły i dodaje zadania
na prośbę zespołu. Na pytania o projekt odpowiada lokalnym modelem AI (Ollama) na podstawie Jiry i dokumentów zespołu –
dane projektu nie trafiają do zewnętrznych usług AI.

To nie jest projekt na pokaz: sami z niego korzystamy na co dzień w naszym zespole projektowym (badania i rozwój) – bot działa
24/7 na naszym serwerze, a w Jirze jest wielokrotnie więcej epików, zadań i decyzji niż osób w zespole. To repozytorium
jest jego publiczną wersją: imiona, nazwy i plan w `data/plan_seed.json` są fikcyjne, sekrety i identyfikatory usunięte.

## Co umie

- **Terminy i przypomnienia** – przypomnienia przed startem i terminem zadania (dni robocze z polskim kalendarzem świąt,
  tylko w godzinach pracy), eskalacja zaległości do lidera obszaru wg prefiksu ID zadania, urlopy (`/urlop`).
  Częstotliwość i pory ustawia się w `config/config.yaml` – każdą wiadomość można przesunąć albo wyłączyć.
- **Rytm zespołu** – brief na kanale przed spotkaniem zespołu, podsumowanie tygodnia, raport zmian w planie dla
  koordynacji, cotygodniowa kopia planu w XLSX.
- **Komendy na Discordzie** – `/moje`, `/zadanie`, `/wtoku`, `/zrobione`, `/blokada`, `/odblokuj`, `/nieaktualne`, `/przesun`,
  `/pomysl`, `/dodaj`, `/akceptuj`, `/ustalenia`, `/ustalone`, `/podsumowanie`, `/urlop`, `/plan`, `/pomoc` oraz
  administracyjne `/mdk-status`, `/mdk-sync`, `/mdk-podglad`, `/mdk-oglos`, `/mdk-tryb`, `/mdk-reindeks`. Zmiany
  z komend trafiają od razu do Jiry (REST API v3, konto usługowe Atlassian).
- **Język: polski albo angielski** – `language: pl` (domyślnie) albo `language: en` w `config/config.yaml`. Po
  angielsku są wtedy nazwy komend (`/my-tasks`, `/done`, `/blocked`, `/reschedule`, `/ask`, `/admin-status` …),
  odpowiedzi, przypomnienia, raporty i odpowiedzi AI. Pełna lista: [docs/en/04-commands.md](docs/en/04-commands.md).
- **Baza wiedzy projektu (lokalny RAG)** – `/zapytaj` i `/podpowiedz`: wyszukiwanie w zadaniach i decyzjach z Jiry oraz
  w zatwierdzonych dokumentach zespołu (`.md`, `.txt`, `.docx`, `.xlsx`, `.pdf`; embeddingi `bge-m3`), odpowiedź modelu
  Bielik 11B przez Ollamę, ze źródłami, pokazywana na Discordzie w trakcie pisania.
- **AI nie zajmuje karty cały czas** – model wczytuje się przy pierwszym pytaniu i zwalnia pamięć GPU po 20 minutach bez
  pytań (`ai.keep_alive`); gdy model się wczytuje, bot od razu o tym informuje. `ai.enabled: false` wyłącza AI,
  przypomnienia działają dalej.
- **Jira Cloud Free** – konto usługowe nie zajmuje miejsca użytkownika; bot czyta Jirę co 10 minut, zmiany z komend widzi
  od razu. Bez webhooków i bez otwartych portów.
- **Pilnowanie zakresu** – wiadomości, dokumenty w indeksie i odpowiedzi AI przechodzą przez filtr treści: bot zajmuje
  się tylko zadaniami i terminami.
- **Plan → Jira** – `tools/jira_seed.py` zakłada w Jirze epiki, zadania, podzadania, decyzje, pomysły i powiązania
  z pliku JSON; tryby `--dry-run`, `--aktualizuj`, `--sprawdz` (różnice plan ↔ Jira) i `--przejmij`. Masowe zmiany bez
  e-maili z Jiry.
- **Tryb próbny** – `shadow` (wszystko tylko do koordynacji) i `live`; podgląd wiadomości na wybrane dni bez wysyłania.

> **▶ [Otwórz demo na żywo](https://gamestheory.org/meczydupek/demo/)** i przeklikaj panel administratora: zadania do akceptacji,
> harmonogram, podgląd najbliższych wiadomości. Fikcyjny zespół, nic się nie zapisuje.

## Jak to działa

```mermaid
flowchart LR
  subgraph Serwer["Twój serwer (Docker Compose)"]
    Bot["Męczydupek<br/>Python 3.12 · APScheduler · SQLite"]
    Ollama["Ollama (opcjonalnie)<br/>LLM + embeddingi"]
    Docs[("Katalog dokumentów<br/>bot tylko czyta")]
    Bot -- "lokalnie, bez publicznego portu" --> Ollama
    Docs -. "indeks po zatwierdzeniu" .-> Bot
  end
  Jira["Jira Cloud<br/>(REST API v3, konto usługowe)"]
  Discord["Discord<br/>(komendy, DM, kanał)"]
  Bot -- "odczyt co 10 min · zapis na komendę" --> Jira
  Bot <-- "połączenie wychodzące" --> Discord
```

## Uruchomienie

> **Pierwszy raz?** [QUICKSTART.pl.md](QUICKSTART.pl.md) pokazuje bota w pięć minut na Twoim
> komputerze, bez Jiry i Discorda, a potem pełne uruchomienie jako listę kroków. Albo otwórz
> [demo panelu administratora](https://gamestheory.org/meczydupek/demo/) – nic nie trzeba instalować.

1. `config/config.example.yaml` → `config/config.yaml`: strona Jiry i cloudId, serwer i kanał Discorda, osoby
   (accountId z Jiry, ID z Discorda), liderzy obszarów, harmonogram.
2. `.env.example` → `.env`: `JIRA_TOKEN` (konto usługowe Atlassian) i `DISCORD_TOKEN`.
3. `docker compose up -d --build` – sam bot; z AI: `docker compose --profile ai up -d --build`.
4. Na Discordzie `/mdk-status` i `/mdk-podglad`, potem `/mdk-tryb live`.

Serwer z Windows: bota włącza i wyłącza dwuklik na `START_BOT--pl.bat` i `STOP_BOT--pl.bat`, a wszystko krok po kroku
opisuje [START_STOP_GUIDE--pl.txt](START_STOP_GUIDE--pl.txt). Wersje angielskie mają końcówkę `--en`.

Krok po kroku (po angielsku): [docs/en/02-getting-started.md](docs/en/02-getting-started.md); po polsku: Jira –
[docs/pl/02_JIRA.md](docs/pl/02_JIRA.md), Discord – [docs/pl/06_DISCORD.md](docs/pl/06_DISCORD.md), serwer –
[RUNBOOK.pl.md](RUNBOOK.pl.md).

## Dokumentacja po polsku

| Dokument | Zawartość |
|---|---|
| [02 Jira](docs/pl/02_JIRA.md) | struktura projektu, typy, statusy, pola, etykiety, filtry, konto usługowe |
| [03 Import planu](docs/pl/03_IMPORT_PLANU.md) | `plan_seed.json` i `tools/jira_seed.py` |
| [04 Specyfikacja bota](docs/pl/04_SPECYFIKACJA_BOTA.md) | przypomnienia, komendy, raporty, tryby, AI, bezpieczeństwo |
| [06 Discord](docs/pl/06_DISCORD.md) | zakładanie bota na Discordzie |
| [08 Instrukcja dla zespołu](docs/pl/08_INSTRUKCJA_DLA_ZESPOLU.md) | komendy i zasady pracy |
| [09 Instrukcja administracyjna](docs/pl/09_INSTRUKCJA_ADMINISTRACYJNA.md) | obsługa przez administratora |
| [10 Panel administratora](docs/pl/10_PANEL_ADMINISTRATORA.md) | panel w przeglądarce: ekrany, zabezpieczenia, uruchomienie |
| [RUNBOOK.pl](RUNBOOK.pl.md) | obsługa na serwerze z Windows i WSL2, instalacja od zera |

Pełna dokumentacja po angielsku (obszerniejsza): [docs/en/](docs/README.md).

## Panel administratora

Opcjonalny panel w przeglądarce na serwerze (`docker compose --profile panel up -d panel`, tylko `127.0.0.1:8780`):
stan bota oraz harmonogram, przypomnienia, osoby i liderzy, AI i tryb – bez edycji YAML; wgrywanie i usuwanie dokumentów bazy
wiedzy; przegląd zadań z Jiry, akceptacja i odrzucanie propozycji z `/dodaj` (zmiany wykonuje bot, jak komendy Discorda). Motyw jasny i ciemny. Każda
zmiana ustawień sprawdzana jak w bocie, zapisana w dzienniku i do cofnięcia. Opis: [docs/pl/10_PANEL_ADMINISTRATORA.md](docs/pl/10_PANEL_ADMINISTRATORA.md).

## Wdrożenie w Twoim zespole

Kod jest jawny, a użytek niekomercyjny bezpłatny: projekty prywatne, szkoły, uczelnie, urzędy i organizacje
charytatywne. **Firmy potrzebują licencji komercyjnej**, którą dostaną od nas.

Bota możesz wdrożyć sam albo z naszą pomocą: struktura projektu w Jirze, konto usługowe, bot na Discordzie, serwer,
import planu i dopasowanie przypomnień do rytmu zespołu. Napisz przez
[formularz na stronie](https://gamestheory.org/meczydupek/#contact) albo w zgłoszeniu (issue) w tym repozytorium.

## Testy i podgląd

```
pip install -r requirements-dev.txt
python scripts/testy.py            # testy, tłumaczenia i typowe pomyłki naraz
python scripts/preview.py --od 01/12/2026 --dni 14
```

Testy i podgląd działają na przykładowym planie z `data/plan_seed.json` – bez Jiry i bez Discorda.

## Stos

Python 3.12 · discord.py · httpx · pydantic · APScheduler · SQLite · holidays · openpyxl · Docker Compose ·
Ollama (opcjonalnie, profil `ai`) · numpy, pypdf, python-docx (AI) · pytest, ruff.

## Licencja

[PolyForm Noncommercial 1.0.0](LICENSE): kod można czytać, uruchamiać, zmieniać i przekazywać dalej w każdym celu
niekomercyjnym.

| Kto | Licencja |
|---|---|
| Użytek prywatny, projekty hobbystyczne, nauka, badania | bezpłatnie |
| Szkoły, uczelnie, publiczne instytuty badawcze, urzędy, organizacje charytatywne | bezpłatnie, niezależnie od źródła finansowania |
| Firmy i każde inne użycie komercyjne | licencja komercyjna od nas: [napisz do nas](https://gamestheory.org/meczydupek/#contact) |

Tabela to skrót; obowiązują warunki z pliku [LICENSE](LICENSE) (po angielsku).
