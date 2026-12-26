# Szybki start

**[Strona](https://gamestheory.org/meczydupek/)** · **[Demo na żywo](https://gamestheory.org/meczydupek/demo/)** ·
**[Dokumentacja](docs/README.md)** · **[English](QUICKSTART.md)**

Trzy drogi: obejrzyj w minutę, wypróbuj na swoim komputerze w pięć minut albo uruchom dla zespołu w około godzinę.

| | Czas | Potrzebujesz |
|---|---|---|
| [1. Obejrzyj](#1-obejrzyj-1-minuta) | 1 minuta | przeglądarki |
| [2. Wypróbuj na swoim komputerze](#2-wypróbuj-na-swoim-komputerze-5-minut) | 5 minut | Pythona 3.12 – bez Jiry i Discorda |
| [3. Uruchom dla zespołu](#3-uruchom-dla-zespołu-około-godziny) | około godziny | Jira Cloud, serwera Discorda, komputera z Dockerem |

## 1. Obejrzyj (1 minuta)

- **[Demo panelu administratora](https://gamestheory.org/meczydupek/demo/)** – prawdziwy panel z fikcyjnym zespołem:
  przegląd, zadania do akceptacji, harmonogram, podgląd wiadomości, motyw jasny i ciemny. Nic się nie zapisuje.
- **[Przykłady na stronie](https://gamestheory.org/meczydupek/)** – brief przed spotkaniem, przypomnienie, odpowiedź
  lokalnego AI i zmiana w Jirze, z prawdziwymi tekstami bota.

## 2. Wypróbuj na swoim komputerze (5 minut)

Podgląd uruchamia kod harmonogramu bota na przykładowym planie i zapisuje do pliku Markdown każdą wiadomość, którą bot
by wysłał. Nie potrzebuje Jiry, Discorda ani tokenów i niczego nie wysyła.

```bash
git clone https://github.com/caspar-11-code/meczydupek.git
cd meczydupek
python -m venv .venv
. .venv/bin/activate                     # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
MECZYDUPEK_CONFIG=config/config.demo.yaml python scripts/preview.py --dni 14 --jezyk pl
```

W PowerShellu na Windows ostatnia linia wygląda tak:

```powershell
$env:MECZYDUPEK_CONFIG = "config/config.demo.yaml"; python scripts/preview.py --dni 14 --jezyk pl
```

Otwórz plik, który poda skrypt (`data/podglad_<data>.md`). Znajdziesz w nim, dzień po dniu przez 14 dni, z adresatem
każdej wiadomości:
- prywatne listy na start,
- przypomnienia przed terminem,
- brief przed spotkaniem zespołu,
- piątkowe podsumowanie,
- eskalacje do liderów obszarów.

Przykładowy plan należy do fikcyjnego, pięcioosobowego zespołu. Bez `--jezyk pl` bot pisze po angielsku.

Testy uruchamiasz tak samo: `python -m pytest` (też bez Jiry i Discorda).

## 3. Uruchom dla zespołu (około godziny)

Większość tej godziny to klikanie w ustawieniach Atlassiana i Discorda. Każdy krok ma link do pełnego opisu.

| # | Krok | Szczegóły |
|---|---|---|
| 1 | **Projekt w Jirze:** Kanban zarządzany przez zespół, dodatkowe typy Decyzja i Pomysł, statusy Pomysły i Zablokowane, pole osób Wsparcie, szacowanie wyłączone. | [02 Jira](docs/pl/02_JIRA.md) |
| 2 | **Konto usługowe i token:** konto usługowe z dostępem do projektu, token API z zakresami (maks. 365 dni), cloudId strony. | [02 Jira](docs/pl/02_JIRA.md), [Getting started §2](docs/en/02-getting-started.md#2-service-account-and-token) |
| 3 | **Bot na Discordzie:** prywatna aplikacja bez uprzywilejowanych intencji, zakresy `bot` i `applications.commands`, kanał bota, ID serwera, kanału i osób. | [06 Discord](docs/pl/06_DISCORD.md) |
| 4 | **Konfiguracja:** `config/config.yaml` z `language: pl`, adres Jiry, ID z Discorda, osoby i liderzy obszarów; tokeny tylko w `.env`. | [config.example.yaml](config/config.example.yaml), [Configuration reference](docs/en/03-configuration.md) |
| 5 | **Twój plan (opcjonalnie):** opisz go w `data/plan_seed.json`, potem próba → założenie → sprawdzenie. | [03 Import planu](docs/pl/03_IMPORT_PLANU.md) |
| 6 | **Start** na komputerze, który działa całą dobę (Linux z Dockerem albo Windows z WSL2). | [RUNBOOK.pl](RUNBOOK.pl.md) |

```bash
cp config/config.example.yaml config/config.yaml   # uzupełnij pola „……”
cp .env.example .env                               # JIRA_TOKEN=… i DISCORD_TOKEN=…
python tools/jira_seed.py                          # opcjonalnie: próba importu planu (nic nie zmienia)
docker compose up -d --build                       # bot startuje w trybie shadow
docker compose logs -f bot
```

### Sprawdź w trybie shadow, potem włącz live

W trybie `shadow` wszystko trafia tylko do koordynacji, z dopiskiem, do kogo by poszło.

1. `/mdk-status` – wersja, tryb, ostatni odczyt Jiry, ważność tokenu.
2. `/mdk-podglad dni:7` – co bot wyśle w najbliższych siedmiu dniach.
3. Obserwuj kilka dni roboczych. Gdy wiadomości wyglądają dobrze: `/mdk-tryb live` (albo `live_from` w config).
   Przy przełączeniu każdy dostaje jedną prywatną listę swoich otwartych zadań i decyzji.
4. Powiedz zespołowi: `/pomoc` na Discordzie pokazuje komendy
   ([instrukcja dla zespołu](docs/pl/08_INSTRUKCJA_DLA_ZESPOLU.md)).

### Dodatki (opcjonalnie)

- **Lokalne AI** (`/zapytaj`, `/podpowiedz`): `docker compose --profile ai up -d --build`, potem pobranie modeli
  ([Specyfikacja, rozdz. 7](docs/pl/04_SPECYFIKACJA_BOTA.md), [AI knowledge base](docs/en/08-ai-knowledge-base.md)).
  Dane projektu nie wychodzą poza Twój serwer.
- **Panel administratora** w przeglądarce. Konto zakładasz poleceniem
  `docker compose --profile panel run --rm panel python -m app.panel.konto dodaj admin`, a panel uruchamiasz poleceniem
  `docker compose --profile panel up -d panel`. Potem otwórz `http://localhost:8780` (zdalnie przez tunel SSH).
  Szczegóły: [10 Panel administratora](docs/pl/10_PANEL_ADMINISTRATORA.md).
- **Skrót do panelu na pulpicie Windows.** Na serwerze z WSL2 robi go sam `START_BOT--pl.bat`, gdy panel już działa. Bez tego pliku wpisz
  w PowerShellu, w katalogu bota: `powershell -ExecutionPolicy Bypass -File deploy\skrot_panelu.ps1`. Skrypt sam znajdzie port,
  sprawdzi, czy panel odpowiada, i położy na pulpicie „Panel Męczydupka” z ikoną bota.

## Gotowe, gdy

- [ ] `/mdk-status` pokazuje świeży odczyt Jiry i datę wygaśnięcia tokenu.
- [ ] `/mdk-podglad` pokazuje oczekiwane wiadomości dla właściwych osób.
- [ ] Koordynacja dostała wiadomość startową, a kopie w trybie shadow wyglądają dobrze.
- [ ] Zespół zna `/pomoc`, `/moje`, `/zrobione` i `/dodaj`.

## Coś nie działa?

- [Typowe problemy w RUNBOOK.pl](RUNBOOK.pl.md#typowe-problemy) i [FAQ (EN)](docs/en/13-faq.md).
- Wolisz, żebyśmy wdrożyli to za Ciebie? Napisz przez [formularz na stronie](https://gamestheory.org/meczydupek/#contact).
