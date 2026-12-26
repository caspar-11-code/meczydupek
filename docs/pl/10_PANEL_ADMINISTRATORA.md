# Panel administratora

Stan: wersja 0.8.1 (26/12/2026; 0.4.0 – pierwsza wersja panelu). Panel jest dodatkiem: bot działa tak samo bez niego, a `config/config.yaml`
i komendy `/mdk-*` na Discordzie dalej działają. Wersja angielska (w publicznej
kopii): `docs/en/11-admin-panel.md`. Obsługa na serwerze: `RUNBOOK.pl.md`, rozdział „Panel administratora”.

## Do czego służy
Mały panel w przeglądarce na serwerze bota: administrator widzi stan bota i zmienia ustawienia bez edycji YAML
i bez Discorda – harmonogram i przypomnienia, osoby i liderów, tryb, bazę wiedzy i AI. Od 0.5.0 także przegląd
zadań z Jiry, akceptacja propozycji z `/dodaj` (od 0.7.0 także odrzucenie) i szybkie akcje na zadaniach (przez bota,
jak komendy Discorda), a od 0.7.0 wgrywanie i usuwanie plików w bazie wiedzy.
Interfejs po polsku i po angielsku (przełącznik u góry strony).

## Zasady
1. **Źródłem planu zostaje Jira.** Panel ustawia bota. Zmiany na zadaniach (akceptacja, Gotowe, W toku, blokada,
   nieaktualne, prośba o przesunięcie) robi bot tymi samymi funkcjami co komendy Discorda; odrzucenie propozycji (od 0.7.0) ma tylko
   panel – bot zamyka ją jako Gotowe z etykietą `odrzucone`. Panel niczego nie usuwa i nie zmienia tytułów, opisów ani
   planu.
2. **Nic nie jest wystawione do internetu.** Panel słucha tylko na `127.0.0.1:8780`. Dostęp zdalny: sieć ZeroTier, tylko z wybranych
   komputerów (`deploy/panel_zerotier.ps1`), albo tunel SSH.
3. **Jedna walidacja.** Panel sprawdza ustawienia tym samym modelem `Config` co bot (`app.config.parse_config`) –
   nie da się zapisać konfiguracji, której bot by nie przyjął.
4. **Każda zmiana do cofnięcia i zapisana.** Zapis atomowy, historia wersji config z przywracaniem, dziennik: kto,
   co, kiedy i z jakiego adresu.
5. **Sekrety nie trafiają do przeglądarki.** Panel nie czyta `.env` (kontener panelu nie dostaje tokenów). Tokeny
   widać tylko jako „ustawiony / brak” (z rekordu stanu bota) i datę wygaśnięcia z config.
6. **Te same zasady treści co bot.** Bez pól na godziny, estymacje, pieniądze i umowy; tekst z zakazanymi słowami nie
   zostanie zapisany.
7. **Samowystarczalny.** Strony generowane na serwerze, bez CDN, zewnętrznych czcionek i skryptów, ścisłe CSP.

## Ekrany
Menu jest w trzech grupach: **Bot** (Przegląd, Zadania, Podgląd, Tryb), **Ustawienia** (Harmonogram, Przypomnienia,
Osoby i liderzy, AI, Baza wiedzy, Wygląd) i **System** (Połączenie z Jirą, Historia i dziennik).

| # | Ekran | Co pokazuje | Co zmienia |
|---|---|---|---|
| 1 | **Przegląd** | pulpit: kafelki ze stanem OK / uwaga / błąd – bot (żyje czy nie, ostatni sygnał, wersja), tryb, ostatni odczyt Jiry, token, zadania (otwarte, po terminie, zablokowane, do akceptacji), AI; oś najbliższych wysyłek („za 5 dni”), ostatnie błędy i prośby (od 0.8.1 skrócony wynik prośby widać w całości w okienku: najechanie, kliknięcie albo Enter) | przyciski „Odczytaj Jirę teraz”, „Przebuduj bazę wiedzy” |
| 2 | **Zadania** (od 0.5.0) | zadania, podzadania i decyzje z ostatniego odczytu Jiry przez bota; filtry: status, osoba, obszar (prefiks ID), rodzaj, szukaj, szybkie: po terminie, zablokowane, do akceptacji, prośby o przesunięcie; kolejka „Do akceptacji” (propozycje z `/dodaj`, przy każdej „zgłasza: …” – imię z dopisku bota w opisie, przypisane po ID konta Discorda); karta zadania: odpowiedzialny, wsparcie, lider, okno, nadrzędne, zależności, etykiety, opis, link do Jiry | akceptacja (osoba + okno; okno opcjonalne, gdy jest termin – jak `/akceptuj`), odrzucenie propozycji (od 0.7.0: osobna strona potwierdzenia z opcjonalnym powodem; bot zamyka zadanie jako Gotowe z etykietą `odrzucone`, nic nie usuwa, zgłaszający z config dostaje wiadomość), Gotowe (od 0.8.0 także przy propozycji, którą ktoś zrobił od ręki), W toku, Zablokuj, Odblokuj, Poproś o przesunięcie (miesiąc + powód; termin w Jirze bez zmian – jak `/przesun`), Oznacz jako nieaktualne (od 0.8.0: powód obowiązkowy, także przy zadaniu już Gotowym – jak `/nieaktualne`; nieaktualne mają osobny status w filtrze i przycisk „Wróć do zadania”); każda akcja po potwierdzeniu, przez kolejkę próśb do bota |
| 3 | **Harmonogram** | okno wysyłki, spotkanie zespołu i brief, podsumowanie tygodnia, codzienna wiadomość, przegląd tygodnia, raport zmian, kraj świąt (kod, np. PL, DE – dni wolne jak w bocie); pod każdym najbliższy termin („wt 29/12/2026 16:00”) | `schedule.*` (z `holidays_country`) |
| 4 | **Przypomnienia** | dni przed startem i terminem, progi eskalacji, przypomnienia o decyzjach i tokenie, wiadomości do koordynacji, szczegóły spóźnień na kanale | `reminders.*`, `coordinator_messages.*`, `public_overdue_details` |
| 5 | **Osoby i liderzy** | osoby z kontem Jiry i ID Discorda, przycisk „Sprawdź w Jirze i na Discordzie” (wynik: jest / brak / nie ustawiono), koordynacja, obszar → lider | `people`, `leaders` (dokładnie jedna koordynacja, lider musi być osobą z listy albo „koordynacja”) |
| 6 | **Podgląd** | co bot wyśle w najbliższych 1–31 dniach, dzień po dniu, z filtrem odbiorcy (to samo co `/mdk-podglad`) | – |
| 7 | **Baza wiedzy** | pliki z katalogu dokumentów, każdy ze stanem: w indeksie (ile fragmentów), nowy, nowa wersja, bez tekstu, nieczytelny albo pominięty, z powodem; wielkość indeksu, ostatnia przebudowa i czy się udała | od 0.7.0 pliki: wgranie (także przeciągnięciem), zastąpienie nową wersją, usunięcie, każde po potwierdzeniu; przebudowa, przebudowa z zatwierdzeniem nowych plików (to samo co `/mdk-reindeks`) |
| 8 | **AI** | włączone, modele dostępne w Ollamie i model w pamięci (z jej API), `keep_alive`, limit dzienny, przechowywanie pytań, wzorce wykluczonych plików | `ai.*` |
| 9 | **Wygląd** (od 0.6.0) | cztery ikony bota do wyboru (zegar, dzwonek, kalendarz, dzięcioł) z podglądem wiadomości na Discordzie i karty przeglądarki; obraz PNG 512 px do pobrania | `icon` – logo i favicon całego panelu, od razu; na życzenie bot ustawia tę samą ikonę jako swój awatar na Discordzie |
| 10 | **Tryb** | bieżący tryb i skąd się wziął (baza czy config), zaplanowane `live_from`, język bota | przełączenie `shadow`/`live` (z hasłem), zaplanowanie albo odwołanie przełączenia, „Język bota” (`language`: polski albo angielski – komendy, wiadomości i odpowiedzi AI; działa po restarcie bota) |
| 11 | **Połączenie z Jirą** | strona, projekt, token „ustawiony” i data wygaśnięcia; test połączenia pokazuje konto bota i wykryte typy, statusy, pola, powiązania | `jira.poll_minutes`, `board_id`, `token_expires`, nazwy własne |
| 12 | **Historia i dziennik** | wersje config z różnicami, logowania i akcje w panelu | przywrócenie wersji (z hasłem) |

Interfejs panelu ma własny język (przełącznik u góry), niezależny od języka bota; nazwy komend w opisach panelu
(`/mdk-podglad` albo `/admin-preview`) idą za językiem bota z config. Wiadomości w Podglądzie i wyniki próśb są
w języku bota.

## Wygląd i obsługa
- Wygląd jak na stronie produktu (landing): te same kolory, logo i favicon SVG (od 0.6.0 ikona do wyboru); nazwa „Męczydupek” w panelu po polsku,
  „AssPainer” po angielsku. Czcionki systemowe, bez zasobów z zewnątrz.
- **Motyw jasny i ciemny** – domyślnie wg ustawień systemu, przełącznik w górnym pasku, wybór zapamiętany
  w przeglądarce (bez mignięcia przy ładowaniu: `static/theme.js` w nagłówku strony).
- **Logowanie:** ekran dzielony (po lewej logo i krótko o bocie, na telefonie tylko formularz), „pokaż hasło”,
  ostrzeżenie o włączonym Caps Lock, jasne komunikaty: złe dane, za dużo prób (z czasem oczekiwania), sesja wygasła,
  wylogowano. Pod formularzem tylko kropka „bot działa / nie odpowiada” – bez danych projektu.
- **Zapis:** komunikat po zapisie, ostrzeżenie przy wyjściu z niezapisanymi zmianami, sprawdzanie pól na bieżąco,
  okno potwierdzenia przed akcjami (przyciski z klawiatury, fokus na „Anuluj”).
- Telefon (od 375 px): menu wysuwane przyciskiem, tabele układane w wiersze albo przewijane w karcie.
- Dostępność: kontrast WCAG 2.1 AA w obu motywach (tekst ≥ 4,5:1, ramki pól i fokus ≥ 3:1 – sprawdza
  `tests/test_panel_contrast.py`), widoczny fokus, obsługa klawiaturą, link „Przejdź do treści”.

Na każdej stronie u góry są ostrzeżenia: bot nie wysłał jeszcze stanu, bot nie odpowiada od ponad 3 minut, config jest
błędny, bot odrzucił config (i pracuje na poprzednim), zmiany czekają na restart bota.

## Jak to działa
- **Osobna usługa** `panel` w tym samym projekcie Compose, za profilem `panel` – bez `--profile panel` w ogóle się nie
  uruchamia. Ten sam obraz co bot (`meczydupek-bot:0.8.1`), polecenie `python -m app.panel` (FastAPI + Jinja2, uvicorn).
  Zabezpieczenia jak bot: bez roota, system plików tylko do odczytu, bez uprawnień (capabilities). Montuje do zapisu
  `config/`, `data/` i katalog dokumentów; bot ma `config/` i dokumenty tylko do odczytu. Bez gniazda Dockera i bez `.env`.
- **Przeładowanie config w bocie:** bot co 30 s sprawdza, czy `config.yaml` się zmienił. Poprawny plik – nowe
  ustawienia od razu, zadania harmonogramu przestawione bez restartu. Błędny – bot zostaje przy poprzedniej wersji
  i zapisuje błąd w rekordzie stanu (panel go pokazuje). Kilka kluczy działa dopiero po restarcie bota: `timezone`,
  `jira.site`, `jira.cloud_id`, `jira.api_base`, `jira.project_key`, `jira.custom_names`, `jira.ids`,
  `discord.guild_id`, `ai.enabled`, `ai.ollama_url`, `ai.embed_model`, `ai.docs_path` i `language` (nazwy komend
  na Discordzie rejestruje się przy starcie) – panel o tym ostrzega. `schedule.holidays_country` i `icon` działają od razu.
- **Prośby panelu do bota** przez tabelę `panel_requests` w bazie bota (`data/meczydupek.db`): odczyt Jiry, podgląd,
  przebudowa indeksu (z zatwierdzeniem plików pokazanych w pytaniu albo bez), zapomnienie usuniętych plików, tryb, sprawdzenie osób, test Jiry, awatar na Discordzie. Bot sprawdza kolejkę co 5 s,
  wykonuje prośby tym samym kodem co komendy `/mdk-*` i zapisuje wynik; panel pokazuje go po odświeżeniu. Prośby
  przerwane restartem bota są oznaczane jako błąd. Bez nowego kanału sieciowego.
- **Pliki bazy wiedzy** (od 0.7.0): panel zapisuje je wprost w katalogu dokumentów i sam ich nie otwiera. Nowy plik czeka na
  „Zatwierdź nowe i przebuduj” i dopiero wtedy bot z niego korzysta; nowa wersja znanego pliku zatwierdzenia nie wymaga, tylko
  przebudowy (przyciskiem albo o 02:00). Po usunięciu panel wysyła prośbę `forget`: bot od razu kasuje fragmenty pliku z indeksu,
  także przy wyłączonym AI. Kosza i pobierania plików nie ma.
- **Akcje na zadaniach** (prośba `task`, od 0.5.0): panel sprawdza dane (osoba z zespołu – nie koordynacja, okno
  MM/RRRR–MM/RRRR, miesiąc, powód bez zakazanych słów), bot sprawdza je jeszcze raz i wykonuje akcję funkcjami komend
  (`/akceptuj`, `/zrobione`, `/wtoku`, `/blokada`, `/odblokuj`, `/nieaktualne`, `/przesun`) w imieniu koordynacji. W komentarzu
  w Jirze zamiast „przez Discord” jest „przez panel administratora: LOGIN”, w powiadomieniach – „koordynacja”.
  Powiadomienia (lider, osoba przypisana, przy propozycji także zgłaszający) idą jak przy komendach. Odrzucenie (`reject`, od 0.7.0, bez komendy na
  Discordzie): najpierw strona potwierdzenia (`/zadania/<klucz>/odrzuc`, serwer przyjmuje tylko `confirmed=1`), potem
  bot czyta zadanie z Jiry jeszcze raz, ustawia Gotowe, zdejmuje `do-akceptacji`, dodaje `odrzucone`, dopisuje komentarz
  z powodem (opcjonalnym) i wysyła wiadomość zgłaszającemu – tylko osobie z config z ID Discorda, nie koordynacji i nie
  gościowi. Zgłaszającego panel i bot czytają z dopisku „Dodane … przez Discord: …” w opisie. Odrzucone zadania,
  podzadania i decyzje bot pomija w danych (przegląd, przypomnienia, briefy, podsumowania, indeks AI); raport zmian
  pisze „Odrzucone”. Powrót propozycji: w Jirze zdjąć `odrzucone`, dodać `do-akceptacji` i przenieść zadanie do Do zrobienia. Po akcji bot odświeża zadanie, więc panel widzi
  zmianę od razu; reszta danych – z odczytu Jiry co `jira.poll_minutes`.
- **Awatar na Discordzie** (prośba `avatar`, od 0.6.0): panel wysyła tylko nazwę ikony, a bot bierze obraz z własnych
  plików (`app/panel/static/awatar-*.png`) – przez panel nie da się wgrać innego obrazu. Discord ogranicza częstość
  zmian awatara; gdy odmówi, panel pokazuje powód. Rysunki: `app/panel/icons.py`, pliki z nich robi `landing/ikona.py`.
- **Rekord stanu** bota (`panel_status` w tej samej bazie, co 30 s): wersja, tryb, ostatni odczyt Jiry, liczba
  elementów, tokeny ustawione/brak, AI, błąd config, klucze czekające na restart.
- **Baza panelu** `data/panel.db`: konta administratorów (skróty argon2), sesje, próby logowania, dziennik, historia
  wersji config. Przed pierwszą zmianą panel zapisuje zastaną wersję pliku, więc da się do niej wrócić.
- **Zapis config:** komentarze w pliku zostają, ale panel ujednolica formatowanie (wyrównanie, listy w jednym wierszu,
  napisy w cudzysłowach). Gdy ktoś w tym czasie zmienił plik ręcznie, panel nie nadpisze jego zmian – pokaże konflikt.

## Bezpieczeństwo
| Temat | Rozwiązanie |
|---|---|
| Sieć | tylko `127.0.0.1:8780`; na serwerze z WSL2 – z przeglądarki Windows pod `http://localhost:8780`. Zdalnie: `http://ADRES_ZEROTIER_SERWERA:8780` z komputerów wpisanych w zaporze (`deploy/panel_zerotier.ps1`: Windows przyjmuje połączenie tylko na adresie ZeroTier i podaje je panelowi) albo `ssh -L 8780:127.0.0.1:8780 <serwer>`, potem `http://localhost:8780`. Nagłówek `Host` sprawdzany (ochrona przed DNS rebinding); dodatkowe nazwy: `MDK_PANEL_HOSTS`. |
| Konta | tylko administratorzy (decyzja 23/12/2026). Konto zakłada się poleceniem na serwerze, nigdy przez stronę; hasło min. 12 znaków. |
| Logowanie | blokada po 5 nieudanych próbach w 15 min (na login i na adres), zdejmowana poleceniem `odblokuj`; wylogowanie po 30 min bezczynności (`MDK_PANEL_IDLE_MINUTES`) i najpóźniej po 12 h. |
| Sesje | po stronie serwera, ciasteczko `HttpOnly`, `SameSite=Strict`, `Secure` za TLS (`MDK_PANEL_SECURE_COOKIE=1`); token CSRF w każdym formularzu; przełączenie trybu i przywrócenie wersji wymagają ponownego hasła. |
| Nagłówki | CSP `default-src 'self'`, `frame-ancestors 'none'`, `X-Frame-Options: DENY`, `nosniff`, `no-referrer`, strony bez cache. Żądanie większe niż 1 MB jest odrzucane (413); wyjątek to wgrywanie plików. |
| Wgrywane pliki | tylko po zalogowaniu i z tokenem CSRF; .docx, .xlsx, .pdf, .txt i .md, do 25 MB na plik, najwyżej 20 plików i 100 MB naraz; treść musi pasować do rozszerzenia, nazwa nie może zawierać ścieżki ani znaków sterujących; zapis przez plik tymczasowy, więc bot nie zobaczy połowy pliku. Czyta je bot, każdy w osobnym procesie (`app/ai/reader.py`) z limitem czasu, pamięci i długości tekstu, bez tokenów. Każde wgranie i usunięcie jest w dzienniku. |
| Sekrety | panel ich nie czyta; tokeny zostają w `.env` bota. Wymiana tokenu – ręcznie wg instrukcji. |
| Dziennik | logowania (udane i nie), każda zmiana z różnicą config, prośby do bota, przywrócenia. |
| Awaria | panel nie działa → bot działa dalej; bot nie działa → panel pokazuje ostatni stan i kolejkuje prośby. |
| Tryb demo | tylko w środowisku pokazowym na fikcyjnych danych: `MDK_PANEL_DEMO=1` z `MDK_PANEL_DEMO_LOGIN` i `MDK_PANEL_DEMO_PASSWORD` pokazuje na ekranie logowania dane konta testowego i odznakę DEMO w panelu. Na serwerze tych zmiennych się nie ustawia; produkcja nie ma domyślnego konta ani hasła (konto zakłada polecenie `konto dodaj`). Bez flagi podpowiedź się nie pokazuje, nawet gdy login i hasło są ustawione (test). |

## Uruchomienie
Polecenia na serwerze (z przedrostkiem WSL) są w `RUNBOOK.pl.md`, rozdział „Panel administratora”. W skrócie:
1. Katalog `config/` musi być zapisywalny dla użytkownika kontenera (`MDK_UID`); katalog dokumentów też, jeśli pliki mają być wgrywane przez panel.
2. Konto: `docker compose --profile panel run --rm panel python -m app.panel.konto dodaj admin` (hasło dwa razy).
   Inne polecenia: `haslo LOGIN`, `usun LOGIN`, `lista`, `odblokuj LOGIN`.
3. Start: `docker compose --profile panel up -d panel`, stop: `docker compose --profile panel stop panel`.
4. Przeglądarka: `http://localhost:8780` (zdalnie przez ZeroTier albo tunel SSH, tabela wyżej).
5. Skrót na pulpicie Windows: robi go START, gdy panel działa, albo ręcznie `powershell -ExecutionPolicy Bypass -File deploy\skrot_panelu.ps1`
   (port znajduje sam; na innym komputerze z `-Adres http://ADRES_SERWERA:8780`).

## Zakres
**W zakresie (zrobione):** dwanaście ekranów z tabeli; PL i EN; testy bez Jiry i Discorda (`tests/test_bridge.py`,
`tests/test_panel_auth.py`, `tests/test_panel_forms.py`, `tests/test_panel_tasks.py`, `tests/test_panel_docs.py`,
`tests/test_panel_look.py`, `tests/test_panel_server.py`, `tests/test_panel_contrast.py`).

**Poza zakresem:** usuwanie czegokolwiek w Jirze, edycja tytułów, opisów i planu (to nadal Jira
i `tools/jira_seed.py`), przypisywanie zadań koordynacji, zarządzanie kontami w Jirze
i na Discordzie, wiele zespołów w jednym panelu, cokolwiek o godzinach, estymacjach, pieniądzach i umowach, wystawienie
panelu wprost do internetu.

**Na później (opcjonalnie):** logowanie przez Discord, instrukcja reverse proxy z TLS i firmowym logowaniem, wymiana tokenu tylko do
zapisu, dostęp tylko do odczytu dla liderów.
