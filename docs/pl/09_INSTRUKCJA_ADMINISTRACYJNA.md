# Męczydupek (MTB) – instrukcja administracyjna

Dla administratora bota (koordynacja) · serwer zespołu · wersja 0.8.0 · stan na 26/12/2026.
Szczegóły techniczne i polecenia awaryjne: `RUNBOOK.pl.md` w katalogu bota.

## Gdzie i jak działa

- Serwer zespołu (Windows 10, karta NVIDIA), katalog bota **`C:\meczydupek_EXE`**.
- Bot działa w osobnej dystrybucji WSL **„meczydupek”** (Ubuntu 24.04 z Dockerem): kontener `meczydupek`
  (bot), `meczydupek-ollama` (AI na karcie GPU 0, dostępne tylko lokalnie) i `meczydupek-panel` (panel
  administratora, też tylko lokalnie). Inne dystrybucje i programy na serwerze są od niego niezależne.
- Autostart: zadanie Harmonogramu **„Meczydupek - autostart”** (konto Windows <konto-bota>). Po restarcie
  serwera bot wstaje sam, po ok. minucie. Kopia bazy co noc (03:15, 14 dni).
- Drugi dysk serwera, folder **`D:\Meczydupek_kopia`**: mały zestaw do odtworzenia bota (program i ustawienia, bez tokenów i bazy),
  odświeżany co noc, z opisem w `JAK_ODTWORZYC.txt`.
- Konta bota: Jira – konto usługowe „Męczydupek” (token ważny do 28/11/2027), Discord – bot
  „Męczydupek (MTB)”. Tokeny są tylko w `C:\meczydupek_EXE\.env`. Na serwerze nie ma prywatnych kont.

## Start i stop

- **`START_BOT--pl.bat`** i **`STOP_BOT--pl.bat`** w katalogu bota – dwuklik na
  koncie <konto-bota>, administrator Windows niepotrzebny. Krok po kroku: `START_STOP_GUIDE--pl.txt`.
- STOP zwalnia kartę GPU 0 (np. przed obliczeniami na całej karcie); po nich START. Panel zatrzymuje się i wstaje
  razem z botem.
- **Polecenia systemu bota** (dalej: „w systemie bota: `docker compose …`”) – w PowerShellu na koncie <konto-bota>,
  pojedynczo, z przedrostkiem: `wsl -d meczydupek -u root --cd C:\meczydupek_EXE -- docker compose …`.
  Samo `wsl -d meczydupek` bez polecenia uruchamia pierwszą konfigurację Ubuntu („Create a default Unix user
  account”) – wtedy Ctrl+C, użytkownika nie zakładać.
- Nie używać `wsl --shutdown` (wyłącza wszystkie dystrybucje WSL na serwerze) ani
  `wsl --unregister meczydupek` (usuwa system bota razem z danymi).

## Panel administratora

- **Z komputera administratora**: włącz ZeroTier i otwórz `http://ADRES_SERWERA:8780` (skrót „Panel Męczydupka” na pulpicie), bez hasła
  serwera. Napis „Niezabezpieczona” przy adresie jest tu normalny: połączenie szyfruje ZeroTier. **Na serwerze**: `http://localhost:8780`
  albo skrót „Panel Męczydupka” na pulpicie, który robi plik START.
- Zapora wpuszcza tylko wpisane komputery. Jak dopisać kolejny albo telefon: `RUNBOOK.pl.md`, „Panel administratora”.
- Logowanie: konto założone poleceniem na serwerze (login `admin`, hasło tylko w menedżerze haseł administratora). Po 5 nieudanych
  próbach blokada na 15 minut, po 30 minutach bezczynności panel sam wylogowuje.
- Wszystko, co da się ustawić w `config\config.yaml`, najwygodniej zmieniać tutaj. Bot przyjmuje zmianę w ciągu 30 sekund, bez restartu,
  a każdą wcześniejszą wersję ustawień przywrócisz z ekranu Historia i dziennik.

| Ekran | Do czego |
|---|---|
| Przegląd | czy bot działa, ostatni odczyt Jiry, najbliższe wysyłki, ostatnie błędy |
| Zadania | przegląd zadań z filtrami, akceptacja albo odrzucenie propozycji z `/dodaj` (widać, kto ją zgłosił), szybkie zmiany statusu, w tym „nieaktualne” z powodem |
| Podgląd | co bot wyśle w najbliższych 1–31 dniach |
| Tryb | próbny albo live, język bota |
| Harmonogram, Przypomnienia | pory wiadomości, dni przed terminem, progi eskalacji |
| Osoby i liderzy | konta w Jirze, ID na Discordzie, kto prowadzi który obszar; przycisk sprawdzenia |
| Baza wiedzy, AI | wgrywanie, zastępowanie i usuwanie dokumentów, przebudowa bazy, ustawienia modelu |
| Wygląd | ikona bota (zegar, dzwonek, kalendarz, dzięcioł), także jako awatar na Discordzie |
| Połączenie z Jirą | test połączenia, data ważności tokenu |
| Historia i dziennik | kto, co i kiedy zmienił; przywracanie |

Polecenia w systemie bota:

- start panelu: `docker compose --profile panel up -d panel`, stop: `docker compose --profile panel stop panel`;
- nowe hasło: `docker compose --profile panel run --rm panel python -m app.panel.konto haslo admin`
  (zamiast `haslo admin`: `dodaj LOGIN` – kolejne konto, `usun LOGIN`, `lista`, `odblokuj LOGIN`).

## Komendy administratora na Discordzie

Widoczne dla administratorów serwera Discord; działają dla administratora bota.

| Komenda | Co robi |
|---|---|
| `/mdk-status` | wersja, tryb (shadow/live), ostatni odczyt Jiry, ważność tokenu, AI, ostatnie błędy |
| `/mdk-sync` | odczyt Jiry od razu (np. po większych zmianach w Jirze) |
| `/mdk-podglad [dni]` | co bot wyśle w najbliższych 1–31 dniach |
| `/mdk-oglos` | ogłoszenie ostatnich zmian w planie na kanale (raport zmian powstaje o 08:00) |
| `/mdk-tryb shadow` albo `live` | tryb próbny (wszystko tylko do koordynacji) albo normalny; przejście na live wysyła każdemu jednorazowo listę zadań |
| `/mdk-reindeks` | przebudowa bazy wiedzy AI (Jira i zatwierdzone dokumenty); lista nowych plików czekających na zatwierdzenie i plików pominiętych |
| `/mdk-reindeks nowe:zatwierdz` | zatwierdzenie nowych plików z katalogu `dokumenty` i przebudowa bazy |

## Co dostaje koordynacja (prywatnie)

- **08:00** w dni robocze – raport zmian w planie (tylko gdy były zmiany).
- **09:00** – przypomnienia z etykietą `przypomnij-raz` (np. ORG-05) i wygasanie tokena Jiry
  (30, 14 i 7 dni wcześniej).
- **piątek 14:00** – pełny raport tygodnia (ze szczegółami spóźnień i blokad).
- Powiadomienia o blokadach, prośbach o termin i nowych zadaniach do akceptacji oraz informacja, gdy ktoś
  ma zablokowane wiadomości prywatne.
- Koordynacja nie dostaje zadań ani przypomnień o zadaniach.

## Tryb i harmonogram

- Tryb **live** od 03/12/2026 08:30 (`live_from` w config); sprawdzenie: `/mdk-status` → „tryb: live”,
  gdyby nie – `/mdk-tryb live`. Powrót do trybu próbnego: `/mdk-tryb shadow`.
- Harmonogram – `config\config.yaml`, sekcja `schedule`: brief we wtorek o 16:00 (spotkanie o 17:00),
  podsumowanie w piątek o 14:00; codzienne przypominajki (`daily_digest`) i poniedziałkowy przegląd
  (`weekly_overview`) są wyłączone.
- Zmiana pór albo włączenie: panel, ekran Harmonogram. Bez panelu: edycja `config\config.yaml` (np. `daily_digest: "09:00"`,
  `weekly_overview: "MON 08:30"`). Bot wczyta zmianę sam w ciągu 30 sekund.

## Baza wiedzy AI – aktualizacja dokumentów

- **Jira** odświeża się w bazie sama co noc o 02:00; od razu – `/mdk-reindeks`.
- **Dokumentami** (.md, .txt, .docx, .xlsx, .pdf) najwygodniej zarządzać w panelu, ekran **Baza wiedzy**:
  1. **nowy plik:** przeciągnij go na pole albo wybierz z dysku, **Wgraj**, potem **Zatwierdź nowe i przebuduj**
     (do 25 MB na plik, najwyżej 20 plików naraz);
  2. **nowa wersja** pliku o tej samej nazwie: zaznacz „Zastąp…”, **Wgraj**, potem **Przebuduj teraz** (albo noc);
  3. **usunięcie:** przycisk przy pliku i potwierdzenie; bot zapomina plik od razu, kosza nie ma.
- Przy każdym pliku widać stan: w indeksie, nowy, nowa wersja, pominięty albo nieczytelny, z powodem.
- **Bez panelu:** pliki leżą w `C:\meczydupek_EXE\dokumenty` (OneDrive nie jest podpięty). Po skopiowaniu na Discordzie
  `/mdk-reindeks` (lista nowych i pominiętych), potem `/mdk-reindeks nowe:zatwierdz`.
- Pomijane: pliki z nazwą o finansach i umowach (`ai.exclude_name_patterns` w config), fragmenty
  o pieniądzach, godzinach i umowach oraz skróty internetowe (.url).

## Zmiany w zespole

- **Nowa osoba:** zaproszenie do Jiry (admin.atlassian.com → Użytkownicy → Zaproś użytkowników; Jira:
  Użytkownik, grupa `jira-users-…`), rola `zespol` na Discordzie, wpis w panelu na ekranie Osoby i liderzy (accountId
  z Jiry, ID z Discorda). To samo wpisz w `config\config.yaml` na komputerze koordynacji (paczka nadpisuje config).
- **Zmiana konta osoby w Jirze:** nowy accountId w config i przepięcie jej zadań skryptem
  `tools/jira_seed.py --aktualizuj` na komputerze koordynacji.
- Kierownik projektu ma dostęp do Jiry do wglądu; nie ma go w config, więc nie dostaje wiadomości bota.

## Zmiany planu (np. po spotkaniu zespołu)

- Na komputerze koordynacji: Excel i `data/plan_seed.json` → `tools/jira_seed.py --aktualizuj --dry-run` →
  zapis → `--sprawdz` (ma być 0 różnic).
- Gdy w planie dochodzą zadania albo kamienie milowe, skopiuj też `data\plan_seed.json` do
  `C:\meczydupek_EXE\data\` i zrestartuj bota (`docker compose restart bot`) – bot bierze z niego
  odpowiedzialnych i kamienie milowe do briefu.

## Aktualizacja kodu bota

1. Na komputerze koordynacji: `python scripts/paczka.py` → `dist\meczydupek_….zip`.
2. Na serwerze: kopia `config\config.yaml` (paczka go nadpisuje).
3. Zawartość folderu `meczydupek` z paczki do `C:\meczydupek_EXE` (zastąpić pliki). `.env`,
   `docker-compose.override.yml`, `wsl\`, `dokumenty\` i dane bota zostają.
4. Porównać `config\config.yaml` z kopią – w sekcji `ai` muszą zostać `enabled: true`,
   `ollama_url: "http://127.0.0.1:11435"`, `gpu_device: "0"`; sekcja `schedule` jak wyżej.
5. W systemie bota (każde polecenie z przedrostkiem `wsl -d meczydupek -u root --cd C:\meczydupek_EXE --`), po kolei:
   `docker compose build bot`, `docker compose --profile ai up -d`, po minucie
   `docker compose logs --since 5m bot` – ma być „Jira: projekt PROJ, elementów: …”, na koniec panel:
   `docker compose --profile panel up -d panel`.
6. Na Discordzie `/mdk-status` – pierwsza linia z nowym numerem wersji.

Powrót do poprzedniej wersji: przywrócić `config\config.yaml` z kopii (starsza wersja nie wystartuje z ustawieniami, których nie
zna), w `docker-compose.yml` wpisać jej numer obrazu (np. `meczydupek-bot:0.2.3`), potem `docker compose up -d bot`.

## Token Jiry (raz w roku; obecny ważny do 28/11/2027)

Bot przypomina 30, 14 i 7 dni wcześniej.

1. admin.atlassian.com → Katalog → Konta usług → „Męczydupek” → nowy token z zakresami `read:jira-work`,
   `write:jira-work`, `read:jira-user`, ważny 365 dni.
2. `C:\meczydupek_EXE\.env` w Notatniku: nowa wartość po `JIRA_TOKEN=`, zapis w UTF-8.
3. `config\config.yaml`: nowa data `jira.token_expires` (DD/MM/RRRR).
4. W systemie bota: `docker compose up -d --force-recreate bot`.
5. Stary token unieważnić.

## Gdy coś nie działa

| Objaw | Co zrobić |
|---|---|
| bot milczy, `/mdk-status` nie odpowiada | w systemie bota: `docker compose --profile ai ps`; gdy system bota nie działa – START |
| po restarcie serwera bot nie wstał | Harmonogram zadań → „Meczydupek - autostart” (włączone? ostatni wynik); START |
| „Jira odrzuca token” | nowy token (wyżej); do tego czasu bot działa na ostatnim odczycie |
| komend nie widać na Discordzie | `docker compose restart bot`; bot musi mieć na serwerze zakres `applications.commands` |
| „Ten bot działa tylko dla zespołu projektu” | osoba potrzebuje roli `zespol` albo wpisu w `people` |
| panel się nie otwiera | włączyć ZeroTier; na serwerze uruchomić zadanie „Meczydupek - panel przez ZeroTier” (Harmonogram zadań) |
| panel: „bot nie odpowiada” | bot nie zapisał stanu od ponad 3 minut – sprawdź bota jak w pierwszym wierszu |
| panel: „Nie mogę zapisać config.yaml” | zamknąć programy, w których plik jest otwarty, i zapisać jeszcze raz |
| AI odpowiada minutami zamiast kilkunastu sekund | karta odcięta od AI: `docker exec meczydupek-ollama nvidia-smi` pokazuje błąd zamiast nazwy karty; pomaga `docker restart meczydupek-ollama` |
| „AI jest chwilowo niedostępne” | `docker compose --profile ai ps` i `docker compose logs ollama`; karta GPU 0 może być zajęta |