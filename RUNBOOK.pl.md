# Męczydupek – obsługa na serwerze

Serwer z Windows 10 i WSL2. Bot działa w osobnej dystrybucji WSL **„meczydupek”** (Ubuntu 24.04
z Dockerem), niezależnie od innych dystrybucji i programów na serwerze. Katalog bota: `C:\meczydupek_EXE`
(w systemie bota: `/mnt/c/meczydupek_EXE`).

**Start i stop:** `START_BOT--pl.bat` i `STOP_BOT--pl.bat` (dwuklik, konto
Windows <konto-bota>), krok po kroku: `START_STOP_GUIDE--pl.txt`.

## Jak to jest zbudowane
| Element | Gdzie |
|---|---|
| Autostart | Harmonogram zadań → „Meczydupek - autostart”: konto <konto-bota> bez zapisanego hasła; przy starcie systemu i co 5 min uruchamia dystrybucję „meczydupek” i trzyma ją włączoną |
| System bota | dystrybucja WSL „meczydupek” (konta <konto-bota>), dysk `C:\meczydupek_EXE\wsl\ext4.vhdx`; systemd uruchamia Dockera, Docker – kontenery (`restart: unless-stopped`) |
| Bot | kontener `meczydupek` (obraz `meczydupek-bot:0.8.1` budowany z tego katalogu; numer w `docker-compose.yml`) |
| Panel administratora | kontener `meczydupek-panel` (ten sam obraz, profil `panel`), tylko `127.0.0.1:8780`, a z wybranych komputerów także przez ZeroTier; działa dopiero po założeniu konta i starcie, rozdział „Panel administratora” |
| AI | kontener `meczydupek-ollama` (`ollama/ollama:0.40.19`), karta GPU 0, tylko `127.0.0.1:11435` |
| Ustawienia | `config\config.yaml`; tokeny: `.env` (dostęp: <konto-bota>, administratorzy, SYSTEM) |
| Ustawienia tego serwera | `docker-compose.override.yml` (sieć, miejsce danych, port i karta AI) |
| Dane bota | `/var/lib/meczydupek/data` (z Windows: `\\wsl.localhost\meczydupek\var\lib\meczydupek\data`): baza `meczydupek.db`, indeks AI `ai_index.db`, `backups/`, `exports/`, `logs/` |
| Modele AI | `/var/lib/meczydupek/models` (ok. 13 GB) |
| Dokumenty dla AI | `C:\meczydupek_EXE\dokumenty`: bot je tylko czyta, dodaje i usuwa je panel (ekran „Baza wiedzy”, od 0.7.0) albo ręcznie |

Sieć: sieć WSL jest wspólna dla wszystkich dystrybucji na serwerze, więc Docker w systemie bota ma
wyłączoną własną sieć (bez mostka, bez zmian w zaporze i przekazywaniu pakietów), a kontenery korzystają
z sieci systemu. Bot niczego nie nasłuchuje – sam łączy się z Jirą (api.atlassian.com) i Discordem. Panel słucha
tylko lokalnie, pod adresem `127.0.0.1:8780`; wejście przez ZeroTier podaje mu Windows (rozdział „Panel administratora”).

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
| po zmianie `config.yaml` | od 0.4.0 nic: bot sam wczytuje plik w ciągu 30 s (log: „Konfiguracja przeładowana bez restartu”); kilka kluczy działa dopiero po restarcie – log i panel podają które |
| restart bota | `docker compose restart bot` |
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
(np. `daily_digest: "09:00"`, `weekly_overview: "MON 08:30"`): ekran Harmonogram w panelu administratora albo
edycja sekcji `schedule` w `config\config.yaml`. Od 0.4.0 bot przestawia harmonogram sam w ciągu 30 s, bez restartu
(w starszych wersjach: `docker compose up -d --force-recreate bot`).

## Panel administratora
Opcjonalny panel w przeglądarce (od 0.4.0): ten sam obraz co bot, słucha tylko na `127.0.0.1:8780`. Opis ekranów
i zabezpieczeń: `docs/pl/10_PANEL_ADMINISTRATORA.md`. Polecenia w systemie bota (z przedrostkiem jak wyżej):

| Co | Polecenie (w systemie bota) |
|---|---|
| raz: czy panel może zapisać config | `docker compose --profile panel run --rm panel sh -c "touch config/.proba && rm config/.proba && echo OK"` – ma być `OK`; inaczej katalog `C:\meczydupek_EXE\config` musi być do zapisu dla `MDK_UID` |
| raz: czy panel może wgrywać pliki | `docker compose --profile panel run --rm panel sh -c "touch /docs/.proba && rm /docs/.proba && echo OK"` – ma być `OK`; inaczej ekran „Baza wiedzy” tylko pokazuje pliki |
| konto administratora | `docker compose --profile panel run --rm panel python -m app.panel.konto dodaj admin` (hasło dwa razy, min. 12 znaków; wpisuje je administrator, nie zapisujemy go nigdzie) |
| inne polecenia konta | `… app.panel.konto haslo LOGIN` (nowe hasło), `usun LOGIN`, `lista`, `odblokuj LOGIN` (po 5 nieudanych logowaniach) |
| start / stop panelu | `docker compose --profile panel up -d panel` / `docker compose --profile panel stop panel` |
| logi panelu | `docker compose --profile panel logs --since 24h panel` |

Otwieranie:
- na serwerze: `http://localhost:8780` (WSL przekazuje `localhost` do Windows);
- z komputera administratora, przy włączonym ZeroTier: `http://ADRES_SERWERA:8780` (adres serwera w sieci ZeroTier), bez hasła serwera;
- awaryjnie przez tunel SSH: `ssh -L 8780:127.0.0.1:8780 <serwer>`, potem `http://localhost:8780` u siebie.

Skrót „Panel Męczydupka” na pulpicie Windows:
- na serwerze robi go START, gdy panel działa, a takiego skrótu jeszcze nie ma (wyłączenie: `set "SKROT="` na początku pliku START);
- ręcznie, bez administratora: `powershell -ExecutionPolicy Bypass -File C:\meczydupek_EXE\deploy\skrot_panelu.ps1`. Port znajduje sam
  (usługa `panel` w plikach Compose) i sprawdza, czy panel odpowiada;
- na innym komputerze: ten sam skrypt z `-Adres http://ADRES_SERWERA:8780`. Bez plików bota: prawy przycisk na pulpicie → Nowy → Skrót i adres panelu.

Wejście przez ZeroTier ustawia `deploy\panel_zerotier.ps1` (PowerShell administratora na serwerze). Zapora wpuszcza tylko wymienione
komputery, a na pozostałych adresach serwera nic nie słucha. Kolejny komputer albo telefon: uruchom skrypt jeszcze raz
z pełną listą adresów z programu ZeroTier, `powershell -ExecutionPolicy Bypass -File C:\meczydupek_EXE\deploy\panel_zerotier.ps1 -Adres ADRES_SERWERA -Komputery ADRES_1,ADRES_2`.
Cofnięcie: ta sama komenda z samym `-Usun`, potem `docker compose --profile panel up -d panel`.

- Panel nie widzi tokenów (kontener panelu nie dostaje `.env`). Każda zmiana jest w „Historia i dziennik”,
  z przywróceniem dowolnej wcześniejszej wersji `config.yaml`.
- Przyciski, które wymagają bota (odczyt Jiry, podgląd, baza wiedzy, tryb, sprawdzenie osób, test Jiry, awatar na
  Discordzie z ekranu „Wygląd”, akcje na ekranie „Zadania”: akceptacja, odrzucenie propozycji, Gotowe, W toku,
  blokada, odblokowanie, nieaktualne, prośba o przesunięcie), trafiają do kolejki w bazie bota; bot wykonuje je w ciągu kilku sekund. Gdy bot nie działa,
  panel to pokazuje, a prośby czekają.
  Akcje na zadaniach bot robi w imieniu koordynacji, z loginem panelu w komentarzu w Jirze; nic się nie usuwa
  (odrzucona propozycja zostaje w Jirze jako Gotowe z etykietą `odrzucone`; powrót: zdjąć `odrzucone`, dodać
  `do-akceptacji` i przenieść zadanie do Do zrobienia). „Nieaktualne” (od 0.8.0) to też Gotowe, z etykietą
  `nieaktualne`; powrót: „Wróć do zadania” w panelu albo `/wtoku <ID>`.
- Pliki na ekranie „Baza wiedzy” panel zapisuje i usuwa wprost w `C:\meczydupek_EXE\dokumenty`, bez kosza, więc oryginał warto mieć u siebie.
  Jeśli panel ma ten katalog tylko czytać: w `docker-compose.override.yml`, w usłudze `panel`, dopisz w `volumes` wiersz `- ./dokumenty:/docs:ro`
  i uruchom `docker compose --profile panel up -d panel`.
- Tryb demo (`MDK_PANEL_DEMO`, podpowiedź logowania na ekranie) – tylko na fikcyjnych danych poza serwerem. Na serwerze
  tych zmiennych nie ustawiamy; konto zakłada się zawsze poleceniem `konto dodaj`.
- Panel wstaje razem z botem: po restarcie serwera i po plikach STOP i START. Zatrzymany poleceniem `stop panel` zostaje
  wyłączony do następnego `up -d panel`.
- Dane panelu: `/var/lib/meczydupek/data/panel.db` (konta, sesje, dziennik, historia config). Codzienna kopia obejmuje
  tylko bazę bota – po utracie `panel.db` wystarczy założyć konto od nowa (config zostaje bez zmian).
- Pierwszy zapis z panelu ujednolica formatowanie `config.yaml` (wyrównanie, listy w jednym wierszu); komentarze
  zostają, a wersja sprzed zmiany jest w historii.

## Aktualizacja kodu
1. Zrób kopię `config\config.yaml` – paczka go nadpisuje.
2. Rozpakuj paczkę (`meczydupek_*.zip`) i skopiuj zawartość jej folderu `meczydupek` do `C:\meczydupek_EXE`,
   zastępując pliki. `.env`, `docker-compose.override.yml`, `wsl\`, `dokumenty\` i dane bota nie są
   w paczce, więc zostają.
3. Porównaj `config\config.yaml` z kopią. Na tym serwerze w sekcji `ai` muszą zostać: `enabled: true`,
   `ollama_url: "http://127.0.0.1:11435"`, `gpu_device: "0"`.
4. W systemie bota, po kolei: `docker compose build bot`, potem `docker compose --profile ai up -d`, a po
   ok. minucie `docker compose logs --since 5m bot` – ma być „Jira: projekt PROJ, elementów: …”. Gdy działa panel:
   jeszcze `docker compose --profile panel up -d panel`, inaczej zostanie na starym obrazie.
   Budujemy tylko `bot` (panel ma ten sam obraz).
   Panel sprawdza się po zalogowaniu, na kopii danych: `sh -c "docker exec -i meczydupek-panel python - < scripts/obchod_panelu.py"`,
   na końcu ma być „błędy: 0”.
5. Na Discordzie `/mdk-status` – pierwsza linia z nowym numerem wersji.

Powrót do poprzedniej wersji (gdyby nowa nie działała): w `docker-compose.yml` wpisz poprzedni numer obrazu
(np. `meczydupek-bot:0.2.3`), potem `docker compose up -d bot`; panel zatrzymaj, gdy starsza wersja go nie ma (przed 0.4.0). Poprzedni obraz zostaje na serwerze, więc nic
się nie buduje. Starsza wersja nie wystartuje z kluczami, których nie zna (`icon` od 0.6.0, `language`
i `schedule.holidays_country` od 0.3.0) – najpierw przywróć `config\config.yaml` z kopii z kroku 1.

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

**Mały zestaw do odtworzenia bota na drugim dysku** (od 26/12/2026): `D:\Meczydupek_kopia`, dysk USB przy serwerze. Jeden ZIP z programem i ustawieniami
(ok. 0,7 MB), obok poprzednia wersja i `JAK_ODTWORZYC.txt` z krokami. Celowo bez tokenów, bazy, dokumentów i modeli AI.
- Odświeża go codziennie o 04:00 zadanie „Meczydupek - kopia na drugi dysk”, tylko gdy coś się zmieniło. Uszkodzony `config.yaml` nie nadpisze dobrej kopii.
- Od razu, w PowerShellu na koncie <konto-bota>: `powershell -ExecutionPolicy Bypass -File C:\meczydupek_EXE\deploy\kopia_na_dysk.ps1 -Cel D:\Meczydupek_kopia`.
- Codzienną kopię włącza ta sama komenda z `-Codziennie`, a wyłącza samo `-Usun` (PowerShell administratora).

## AI (lokalnie na tym serwerze)
- Model językowy Bielik 11B v3.1 (`SpeakLeash/bielik-11b-v3.1-instruct:Q8_0`) i model wyszukiwania
  `bge-m3`, w kontenerze `meczydupek-ollama` na karcie GPU 0. Dane nie wychodzą poza serwer.
- Komendy na Discordzie: `/zapytaj`, `/podpowiedz`; administrator: `/mdk-reindeks` (przebudowa indeksu
  i lista nowych plików), `/mdk-reindeks nowe:zatwierdz` (zatwierdzenie nowych plików).
- Modele zajmują pamięć karty tylko przez 20 min od ostatniego pytania (`ai.keep_alive` w config), potem ją
  zwalniają; przy następnym pytaniu bot pisze, że model się wczytuje. Odpowiedź pojawia się w trakcie pisania. Przed
  obliczeniami, które potrzebują całej karty GPU 0, najprościej uruchomić STOP, a po nich START.
- Karta jest podana kontenerowi wprost (`devices: /dev/dxg` w `docker-compose.override.yml`, od 25/12/2026). Bez tego
  każda nocna aktualizacja systemu (`systemctl daemon-reload`) odcinała AI od karty i model liczył na procesorze.
  Sprawdzenie: `docker exec meczydupek-ollama nvidia-smi` ma pokazać kartę.
- Wiedza: zadania, decyzje, pomysły i epiki z Jiry (indeks odświeża się sam o 02:00) oraz zatwierdzone
  dokumenty z `C:\meczydupek_EXE\dokumenty`.
- **Dokumenty** (opcjonalnie): pliki .md, .txt, .docx, .xlsx, .pdf, np. opis projektu albo notatki ze
  spotkań. Najprościej w panelu, ekran „Baza wiedzy”: „Wgraj”, potem „Zatwierdź nowe i przebuduj”; tam też wgrywa się
  nową wersję pliku, usuwa go i widać, z których plików bot korzysta. Pliki, których nazwa wskazuje na finanse albo umowy
  (`ai.exclude_name_patterns` w config), są pomijane, tak samo fragmenty o pieniądzach, godzinach i umowach.
  Plik skopiowany do katalogu ręcznie zatwierdza się w panelu albo na Discordzie: `/mdk-reindeks` (lista nowych
  i pominiętych plików), a gdy lista jest dobra: `/mdk-reindeks nowe:zatwierdz`. To samo w systemie bota: `docker compose exec bot python -m app.ai.assistant --lista`, potem
  `docker compose exec bot python -m app.ai.assistant --indeksuj`. Bez zatwierdzenia nowe pliki nie trafiają
  do indeksu. Każdy plik bot czyta w osobnym procesie, z limitem czasu i pamięci: uszkodzony albo za duży dostaje stan
  „nie udało się odczytać”, a reszta działa dalej.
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
| Panel: „Nie mogę zapisać config.yaml” | katalog `config` musi być do zapisu dla `MDK_UID` (test w rozdziale „Panel administratora”); plik zostaje bez zmian |
| Panel: „Panel może ten katalog tylko czytać” | katalog `dokumenty` musi być do zapisu dla `MDK_UID` (test w rozdziale „Panel administratora”) |
| Panel: „Ostatnia przebudowa się nie udała” | bot korzysta z poprzedniego indeksu; zwykle AI było niedostępne: sprawdź je jak niżej, potem „Przebuduj teraz” |
| Panel: „bot nie odpowiada” | bot nie zapisał stanu od ponad 3 min – sprawdź bota jak wyżej |
| panel nie otwiera się pod adresem ZeroTier | czy ZeroTier jest włączony i czy adres tego komputera jest w regule zapory „Meczydupek - panel przez ZeroTier”; potem w Harmonogramie zadań uruchomić zadanie o tej samej nazwie (zakłada przekierowanie od nowa) |
| AI odpowiada minutami zamiast kilkunastu sekund | `docker exec meczydupek-ollama nvidia-smi`; gdy zamiast karty jest błąd: `docker restart meczydupek-ollama` i sprawdzić, czy w `docker-compose.override.yml` jest `/dev/dxg` |
| „AI jest chwilowo niedostępne” | czy działa `meczydupek-ollama` (`docker compose --profile ai ps`, `docker compose logs ollama`); karta GPU 0 może być zajęta innymi obliczeniami |

## Sieć skanuje HTTPS (proxy, antywirus)
Objaw: `CERTIFICATE_VERIFY_FAILED` przy budowie albo w logach. Weryfikacji certyfikatów nie wyłączamy.
1. Zdobądź certyfikat główny proxy (PEM) od administratora sieci i zapisz jako `config\proxy.pem`.
2. Budowa w systemie bota: `docker build --network host --secret id=ca,src=config/proxy.pem -t meczydupek-bot:<wersja> .`
   (numer jak w `docker-compose.yml`; bez `--network host` budowa na tym serwerze nie ma sieci), potem `docker compose --profile ai up -d`.
3. Działanie: w systemie bota `bash -c "cat /etc/ssl/certs/ca-certificates.crt config/proxy.pem > config/ca.pem"`
   (przekierowanie `>` musi być w cudzysłowie, inaczej wykona je PowerShell), w `.env` dopisz
   `SSL_CERT_FILE=/app/config/ca.pem`, potem `docker compose up -d --force-recreate bot`.

## Instalacja od zera (np. inny serwer z Windows i kartą NVIDIA)
Masz zestaw z drugiego dysku (`Meczydupek_odtworzenie.zip`)? Rozpakuj go do `C:\meczydupek_EXE`: są w nim program i ustawienia. Bez kopii bazy wpisz przed startem
`mode: live` w `config\config.yaml`. Inaczej bot uzna, że startuje pierwszy raz, i jeszcze raz wyśle wszystkim listy startowe.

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
6. `START_BOT--pl.bat`, potem w systemie bota
   `docker compose exec bot python -m app.ai.assistant --indeksuj` (albo `/mdk-reindeks nowe:zatwierdz`).
7. Panel: konto i start z rozdziału „Panel administratora”, dokumenty na ekranie „Baza wiedzy”, wejście z innego komputera przez `deploy\panel_zerotier.ps1`.
8. Prawa do katalogu bota (rozdział niżej) i codzienna kopia zestawu („Kopie zapasowe i odtwarzanie”).

(`deploy/instaluj.sh` służy do instalacji na serwerze z samym Linuksem – tutaj nie jest potrzebny.)

## Zmiany poza katalogiem bota (stan 26/12/2026)
- Dystrybucja WSL „meczydupek” (konta <konto-bota>; dysk w `C:\meczydupek_EXE\wsl`). W niej: Ubuntu 24.04
  z aktualizacjami, Docker Engine i Compose (download.docker.com), NVIDIA Container Toolkit
  (nvidia.github.io), sqlite3, konto systemowe `meczydupek` (uid/gid 10001), `/etc/wsl.conf`,
  `/etc/docker/daemon.json`, dane i modele w `/var/lib/meczydupek`.
- Zadanie Harmonogramu zadań „Meczydupek - autostart” (konto <konto-bota>, bez najwyższych uprawnień; konto
  <konto-bota> może je włączać, wyłączać i uruchamiać).
- Wejście do panelu przez ZeroTier (25/12/2026, `deploy\panel_zerotier.ps1`): reguła zapory i zadanie Harmonogramu zadań
  „Meczydupek - panel przez ZeroTier” (konto SYSTEM) oraz przekierowanie portu 8780 na adresie ZeroTier
  (`netsh interface portproxy show all`). Skrypt z `-Usun` cofa wszystkie trzy.
- Skrót „Panel Męczydupka” na pulpicie konta <konto-bota> (od 0.7.1 robi go START; można go po prostu usunąć).
- Uprawnienia katalogu `C:\meczydupek_EXE` (26/12/2026): tylko <konto-bota>, SYSTEM i Administratorzy, bez dziedziczenia z dysku C, więc inne konto
  wejdzie tu tylko jako administrator. Ustawienie: `icacls C:\meczydupek_EXE /inheritance:r /grant:r "<konto-bota>:(OI)(CI)F" "*S-1-5-18:(OI)(CI)F" "*S-1-5-32-544:(OI)(CI)F"`,
  cofnięcie: `icacls C:\meczydupek_EXE /reset`. Plik `.env` i dysk `wsl\ext4.vhdx` mają własne, osobno zamknięte prawa.
- Folder `D:\Meczydupek_kopia` (dostęp jak do katalogu bota) i zadanie Harmonogramu zadań „Meczydupek - kopia na drugi dysk” (konto <konto-bota>, bez najwyższych
  uprawnień). Zadanie usuwa `deploy\kopia_na_dysk.ps1 -Usun`.
- Bez zmian: `.wslconfig`, inne dystrybucje WSL i ich zadania, Docker Desktop, sterowniki NVIDIA i CUDA,
  usługi Windows, pozostałe reguły zapory i porty.
