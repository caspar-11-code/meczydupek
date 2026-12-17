# Męczydupek – obsługa na serwerze

Serwer z Windows 10 i WSL2. Bot działa w osobnej dystrybucji WSL **„meczydupek”** (Ubuntu 24.04
z Dockerem), niezależnie od innych dystrybucji i programów na serwerze. Katalog bota: `C:\meczydupek_EXE`
(w systemie bota: `/mnt/c/meczydupek_EXE`).

**Start i stop:** `!!!_START_BOTA_MECZYDUPEK.bat` i `!!!_STOP_BOTA_MECZYDUPEK.bat` (dwuklik, konto
Windows <konto-bota>), krok po kroku: `!!!_INSTRUKCJA_START_STOP_RECZNIE.txt`.

## Jak to jest zbudowane
| Element | Gdzie |
|---|---|
| Autostart | Harmonogram zadań → „Meczydupek - autostart”: konto <konto-bota> bez zapisanego hasła; przy starcie systemu i co 5 min uruchamia dystrybucję „meczydupek” i trzyma ją włączoną |
| System bota | dystrybucja WSL „meczydupek” (konta <konto-bota>), dysk `C:\meczydupek_EXE\wsl\ext4.vhdx`; systemd uruchamia Dockera, Docker – kontenery (`restart: unless-stopped`) |
| Bot | kontener `meczydupek` (obraz `meczydupek-bot:0.2.3` budowany z tego katalogu; numer w `docker-compose.yml`) |
| AI | kontener `meczydupek-ollama` (`ollama/ollama:0.40.19`), karta GPU 0 (PCI 41:00.0), tylko `127.0.0.1:11435` |
| Ustawienia | `config\config.yaml`; tokeny: `.env` (dostęp: <konto-bota>, administratorzy, SYSTEM) |
| Ustawienia tego serwera | `docker-compose.override.yml` (sieć, miejsce danych, port i karta AI) |
| Dane bota | `/var/lib/meczydupek/data` (z Windows: `\\wsl.localhost\meczydupek\var\lib\meczydupek\data`): baza `meczydupek.db`, indeks AI `ai_index.db`, `backups/`, `exports/`, `logs/` |
| Modele AI | `/var/lib/meczydupek/models` (ok. 13 GB) |
| Dokumenty dla AI | `C:\meczydupek_EXE\dokumenty` (bot czyta je tylko do odczytu) |

Sieć: sieć WSL jest wspólna dla wszystkich dystrybucji na serwerze, więc Docker w systemie bota ma
wyłączoną własną sieć (bez mostka, bez zmian w zaporze i przekazywaniu pakietów), a kontenery korzystają
z sieci systemu. Bot niczego nie nasłuchuje – sam łączy się z Jirą (api.atlassian.com) i Discordem.

## Polecenia
Polecenia systemu bota wpisuje się w PowerShellu na koncie <konto-bota> (administrator niepotrzebny),
pojedynczo (Windows PowerShell nie obsługuje `&&`), zawsze z przedrostkiem:
```
wsl -d meczydupek -u root --cd C:\meczydupek_EXE -- <polecenie>
```
np. `wsl -d meczydupek -u root --cd C:\meczydupek_EXE -- docker compose --profile ai ps`. Dalej
„w systemie bota: `docker compose …`” oznacza polecenie z tym przedrostkiem.

| Co | Polecenie (w systemie bota) |
|---|---|
| stan | `docker compose --profile ai ps` (bot zdrowy = `healthy`) albo `/mdk-status` na Discordzie |
| logi | `docker compose logs --since 24h bot` (pełne: `/var/lib/meczydupek/data/logs/`) |
| restart bota, np. po zmianie `config.yaml` | `docker compose restart bot` |
| restart po zmianie `.env` | `docker compose up -d --force-recreate bot` |
| stop / start kontenerów | `docker compose --profile ai stop` / `docker compose --profile ai up -d` |

**Samo `wsl -d meczydupek` (bez polecenia po `--`) uruchamia pierwszą konfigurację Ubuntu** z pytaniem
„Create a default Unix user account” – system bota od instalacji działa tylko na poleceniach (autostart,
START/STOP). Wtedy Ctrl+C albo zamknięcie okna; użytkownika nie zakładać. Bot działa dalej.

**Nie używać:** `wsl --shutdown` (wyłącza wszystkie dystrybucje WSL na serwerze) ani
`wsl --unregister meczydupek` (usuwa system bota razem z danymi i modelami).

## Tryb pracy i harmonogram
Od 02/12/2026 bot działał w trybie **shadow** (wszystkie wiadomości tylko do koordynacji). Przejście na
**live** jest zaplanowane w `config\config.yaml`: `live_from: "03/12/2026 08:30"`. O tej porze bot sam
przełącza tryb i wysyła każdemu jednorazowo listę jego otwartych zadań (tak jak `/mdk-tryb live`), a
koordynacja dostaje potwierdzenie. Tryb jest potem zapisany w bazie bota i ma pierwszeństwo przed `mode`
w config. Powrót do trybu próbnego: `/mdk-tryb shadow`. Stan: `/mdk-status`, podgląd: `/mdk-podglad`.

| Kiedy (dni robocze) | Co | Do kogo |
|---|---|---|
| wtorek 16:00 | krótki brief przed spotkaniem zespołu o 17:00: co teraz, co przegadać | kanał |
| piątek 14:00 | podsumowanie tygodnia; pełny raport | kanał; koordynacja |
| 08:00 | zmiany w planie (tylko gdy były) | koordynacja |
| 09:00 | przypomnienia „przypomnij-raz”, wygasanie tokena (tylko gdy jest o czym) | koordynacja |

Codzienne przypominajki w DM i poniedziałkowy przegląd są wyłączone (`daily_digest: ""`,
`weekly_overview: ""`), zespół sprawdza swoje zadania komendą `/moje`. Zmiana pór albo włączenie
(np. `daily_digest: "09:00"`, `weekly_overview: "MON 08:30"`): edycja sekcji `schedule` w
`config\config.yaml`, potem w systemie bota: `docker compose up -d --force-recreate bot`.

## Aktualizacja kodu
1. Zrób kopię `config\config.yaml` – paczka go nadpisuje.
2. Rozpakuj paczkę (`meczydupek_*.zip`) i skopiuj zawartość jej folderu `meczydupek` do `C:\meczydupek_EXE`,
   zastępując pliki. `.env`, `docker-compose.override.yml`, `wsl\`, `dokumenty\` i dane bota nie są
   w paczce, więc zostają.
3. Porównaj `config\config.yaml` z kopią. Na tym serwerze w sekcji `ai` muszą zostać: `enabled: true`,
   `ollama_url: "http://127.0.0.1:11435"`, `gpu_device: "0"`.
4. W systemie bota, po kolei: `docker compose build bot`, potem `docker compose --profile ai up -d`, a po
   ok. minucie `docker compose logs --since 5m bot` – ma być „Jira: projekt PROJ, elementów: …”.
5. Na Discordzie `/mdk-status` – pierwsza linia z nowym numerem wersji.

Powrót do poprzedniej wersji (gdyby nowa nie działała): w `docker-compose.yml` wpisz poprzedni numer obrazu
(np. `meczydupek-bot:0.2.2`), potem `docker compose up -d bot`. Poprzedni obraz zostaje na serwerze, więc nic
się nie buduje.

## Token Jiry (raz w roku; obecny ważny do 28/11/2027)
Bot przypomina koordynacji 30, 14 i 7 dni wcześniej.
1. admin.atlassian.com → Katalog → Konta usług → „Męczydupek” → nowy token z zakresami `read:jira-work`,
   `write:jira-work`, `read:jira-user`, ważny 365 dni.
2. Otwórz `C:\meczydupek_EXE\.env` Notatnikiem, podmień wartość po `JIRA_TOKEN=`, zapisz w kodowaniu UTF-8.
3. W `config\config.yaml` wpisz nową datę `jira.token_expires` (DD/MM/RRRR).
4. W systemie bota: `docker compose up -d --force-recreate bot`; w logach ma być
   „Jira: projekt PROJ, elementów: …”.
5. Stary token unieważnij.

Token Discorda (gdyby trzeba było go zmienić): Discord Developer Portal → aplikacja „Męczydupek” → Bot →
Reset Token → `DISCORD_TOKEN=` w `.env` → `docker compose up -d --force-recreate bot`.

## Kopie zapasowe i odtwarzanie
Codziennie o 03:15: `/var/lib/meczydupek/data/backups/meczydupek_RRRR-MM-DD.db` (14 dni).
Odtworzenie – w PowerShellu na koncie <konto-bota>, po kolei (RRRR-MM-DD = data kopii):
```
wsl -d meczydupek -u root --cd C:\meczydupek_EXE -- docker compose stop bot
wsl -d meczydupek -u root --cd /var/lib/meczydupek/data -- cp backups/meczydupek_RRRR-MM-DD.db meczydupek.db
wsl -d meczydupek -u root --cd /var/lib/meczydupek/data -- rm -f meczydupek.db-wal meczydupek.db-shm
wsl -d meczydupek -u root --cd /var/lib/meczydupek/data -- chown 10001:10001 meczydupek.db
wsl -d meczydupek -u root --cd C:\meczydupek_EXE -- docker compose start bot
```
Dane zadań są w Jirze; baza bota to tylko wysłane przypomnienia, urlopy, tryb pracy i pytania do AI.

## AI (lokalnie na tym serwerze)
- Model językowy Bielik 11B v3.1 (`SpeakLeash/bielik-11b-v3.1-instruct:Q8_0`) i model wyszukiwania
  `bge-m3`, w kontenerze `meczydupek-ollama` na karcie GPU 0. Dane nie wychodzą poza serwer.
- Komendy na Discordzie: `/zapytaj`, `/podpowiedz`; administrator: `/mdk-reindeks` (przebudowa indeksu
  i lista nowych plików), `/mdk-reindeks nowe:zatwierdz` (zatwierdzenie nowych plików).
- Modele zajmują pamięć karty tylko przez 20 min od ostatniego pytania (`ai.keep_alive` w config), potem ją
  zwalniają; przy następnym pytaniu bot pisze, że model się wczytuje. Odpowiedź pojawia się w trakcie pisania. Przed
  obliczeniami, które potrzebują całej karty GPU 0, najprościej uruchomić STOP, a po nich START.
- Wiedza: zadania, decyzje, pomysły i epiki z Jiry (indeks odświeża się sam o 02:00) oraz zatwierdzone
  dokumenty z `C:\meczydupek_EXE\dokumenty`.
- **Dokumenty** (opcjonalnie): pliki .md, .txt, .docx, .xlsx, .pdf, np. opis projektu albo notatki ze
  spotkań. Pliki, których nazwa wskazuje na finanse albo umowy (`ai.exclude_name_patterns` w config),
  są pomijane, tak samo fragmenty o pieniądzach, godzinach i umowach. Po dodaniu plików na Discordzie:
  `/mdk-reindeks` (lista nowych i pominiętych plików), a gdy lista jest dobra: `/mdk-reindeks nowe:zatwierdz`.
  To samo w systemie bota: `docker compose exec bot python -m app.ai.assistant --lista`, potem
  `docker compose exec bot python -m app.ai.assistant --indeksuj`. Bez zatwierdzenia nowe pliki nie trafiają
  do indeksu.
- Wyłączenie AI: w `config.yaml` `ai.enabled: false`, `docker compose restart bot`, potem
  `docker compose stop ollama`. Przypomnienia działają dalej.

## Typowe problemy
| Objaw | Co zrobić |
|---|---|
| Bot milczy, `/mdk-status` nie odpowiada | `docker compose --profile ai ps`; gdy system bota nie działa – START |
| Po restarcie serwera bot nie wstał | Harmonogram zadań → „Meczydupek - autostart” (czy włączone, ostatni wynik); START |
| Nie startuje: „brak JIRA_TOKEN/DISCORD_TOKEN” | uzupełnij `.env`, `docker compose up -d --force-recreate bot` |
| „Jira odrzuca token” | nowy token (wyżej); bot działa na ostatnim odczycie |
| Komendy nie widać na Discordzie | `discord.guild_id` w config; zaproszenie z zakresem `applications.commands`; `docker compose restart bot` |
| „Ten bot działa tylko dla zespołu projektu” | osoba musi mieć rolę `zespol` albo ID w `people` |
| Ktoś nie dostaje DM | ma zablokowane wiadomości od członków serwera; bot zgłasza to koordynacji |
| `unhealthy` | `docker compose logs bot`; bot sam się restartuje po 10 min zawieszenia |
| „AI jest chwilowo niedostępne” | czy działa `meczydupek-ollama` (`docker compose --profile ai ps`, `docker compose logs ollama`); karta GPU 0 może być zajęta innymi obliczeniami |

## Sieć skanuje HTTPS (proxy, antywirus)
Objaw: `CERTIFICATE_VERIFY_FAILED` przy budowie albo w logach. Weryfikacji certyfikatów nie wyłączamy.
1. Zdobądź certyfikat główny proxy (PEM) od administratora sieci i zapisz jako `config\proxy.pem`.
2. Budowa w systemie bota: `docker build --secret id=ca,src=config/proxy.pem -t meczydupek-bot:0.2.3 .`
   (numer jak w `docker-compose.yml`), potem `docker compose --profile ai up -d`.
3. Działanie: w systemie bota `bash -c "cat /etc/ssl/certs/ca-certificates.crt config/proxy.pem > config/ca.pem"`
   (przekierowanie `>` musi być w cudzysłowie, inaczej wykona je PowerShell), w `.env` dopisz
   `SSL_CERT_FILE=/app/config/ca.pem`, potem `docker compose up -d --force-recreate bot`.

## Instalacja od zera (np. inny serwer z Windows i kartą NVIDIA)
PowerShell na koncie, na którym ma działać bot:
1. `wsl --install Ubuntu-24.04 --name meczydupek --location C:\meczydupek_EXE\wsl --no-launch`
2. `wsl -d meczydupek -u root -- bash /mnt/c/meczydupek_EXE/deploy/wsl_przygotuj.sh system`,
   `wsl --terminate meczydupek`, potem to samo z `docker`, a na koniec z `gpu`.
3. Tokeny w `C:\meczydupek_EXE\.env` (`JIRA_TOKEN`, `DISCORD_TOKEN`).
4. `powershell -ExecutionPolicy Bypass -File C:\meczydupek_EXE\deploy\windows_autostart.ps1`
   (jedno okno administratora).
5. W systemie bota: `docker compose --profile ai up -d ollama`, potem
   `docker compose exec ollama ollama pull SpeakLeash/bielik-11b-v3.1-instruct:Q8_0` i
   `docker compose exec ollama ollama pull bge-m3`.
6. `!!!_START_BOTA_MECZYDUPEK.bat`, potem w systemie bota
   `docker compose exec bot python -m app.ai.assistant --indeksuj` (albo `/mdk-reindeks nowe:zatwierdz`).

(`deploy/instaluj.sh` służy do instalacji na serwerze z samym Linuksem – tutaj nie jest potrzebny.)

## Zmiany poza katalogiem bota (stan 02/12/2026)
- Dystrybucja WSL „meczydupek” (konta <konto-bota>; dysk w `C:\meczydupek_EXE\wsl`). W niej: Ubuntu 24.04
  z aktualizacjami, Docker Engine i Compose (download.docker.com), NVIDIA Container Toolkit
  (nvidia.github.io), sqlite3, konto systemowe `meczydupek` (uid/gid 10001), `/etc/wsl.conf`,
  `/etc/docker/daemon.json`, dane i modele w `/var/lib/meczydupek`.
- Zadanie Harmonogramu zadań „Meczydupek - autostart” (konto <konto-bota>, bez najwyższych uprawnień; konto
  <konto-bota> może je włączać, wyłączać i uruchamiać).
- Uprawnienia pliku `C:\meczydupek_EXE\.env`: tylko <konto-bota>, SYSTEM i Administratorzy.
- Bez zmian: `.wslconfig`, inne dystrybucje WSL i ich zadania, Docker Desktop, sterowniki NVIDIA i CUDA,
  zapora, usługi Windows, otwarte porty.
