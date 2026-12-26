# Specyfikacja bota „Męczydupek”

## 1. Cel i wymagania
Męczydupek pilnuje terminów zespołu projektu: przypomina o zadaniach i sprawach do ustalenia, robi
podsumowania, zbiera pomysły i dodaje zadania na prośbę zespołu. W drugim etapie odpowiada na pytania
o projekt na podstawie Jiry i dokumentów, lokalnym modelem językowym na serwerze.

Najważniejsze wymagania:
- działa sam, 24/7; po restarcie serwera wstaje bez logowania użytkownika;
- najwyżej jedna zbiorcza wiadomość prywatna na osobę dziennie;
- plan (daty, osoby) zmieniają ludzie w Jirze – bot tylko zmienia statusy na prośbę, dodaje pomysły,
  komentarze i nowe zadania do akceptacji;
- nigdy nie mówi o godzinach, estymacjach, pieniądzach, stawkach ani umowach;
- dane i model AI zostają na serwerze; poza nim tylko Jira i Discord.

## 2. Źródło danych: Jira
- Klient REST (`https://api.atlassian.com/ex/jira/{cloudId}`, token konta usługowego z `.env`).
- Odczyt co 10 min (config): zadania, podzadania, decyzje, pomysły projektu PROJ z polami: klucz, tytuł,
  typ, status (ID i kategoria), osoba przypisana, „Wsparcie”, data startu, termin, etykiety, rodzic,
  powiązania, data ostatniej zmiany. Bez webhooków – żadnych portów przychodzących na serwerze.
- ID z planu: z początku tytułu (`^(R[1-7]|P[89]|ORG|PR)-\d{2}` dla zadań, `^[ZUAS]\d+` dla decyzji);
  nowe zadania bez ID planu rozpoznawane po kluczu Jiry.
- Osoby: mapowanie accountId Jiry ↔ imię ↔ ID Discorda w config. Damian = koordynacja.
- Kto odpowiada za zadanie: osoba przypisana. Gdy pusta: dla `do-przypisania` i `liderzy` – osoby
  z pola `odpowiedzialni` w `data/plan_seed.json` (po ID planu); dla `zespol` (i dawnej `koordynacja`)
  – cały zespół; w innym wypadku – lider epiku, a gdy liderem jest koordynacja (PR, decyzje) – cały
  zespół.
- **Etykieta `przypomnij-raz` (29/11/2026):** zadanie poza przypomnieniami, eskalacjami, przeglądami
  i raportami o spóźnieniach; jedno przypomnienie dla koordynacji (pierwszy dzień roboczy miesiąca
  przed miesiącem terminu), potem cisza.
- **Koordynacja (decyzja z 29/11/2026):** nie ma zadań i nie dostaje przypomnień, eskalacji ani
  powiadomień o blokadach i prośbach – tylko sprawy techniczne (start, błędy Jiry, token) oraz raport
  piątkowy i raport zmian w planie (`coordinator_messages` w config). Blokady i prośby o przesunięcie
  są w obu raportach.
- Stan lokalny w SQLite: ostatni odczyt (do raportu zmian), wysłane przypomnienia, urlopy, licznik pytań AI.

## 3. Przypomnienia
Wiadomości tylko w dni robocze (pn–pt bez świąt w Polsce – biblioteka `holidays`, kraj PL; 24/12 jest
dniem wolnym od 2025 r.), w godzinach 08:00–18:00, strefa Europe/Warsaw. Przypomnienie „przed terminem”
wypadające w dzień wolny → poprzedni dzień roboczy; „po terminie” → następny dzień roboczy.

### 3.1. Harmonogram (sekcja `schedule` w config)
Ustawienie zespołu od 03/12/2026 (decyzja koordynacji): bez codziennych wiadomości – prywatnie bot
odpowiada na komendy (`/moje`, `/ustalenia`, `/podsumowanie`), a regularnie pisze dwa razy w tygodniu:
- **Wtorek 16:00 – krótki brief na kanale przed spotkaniem zespołu (wtorek 17:00)**
  (`team_meeting: "TUE 17:00"`, `meeting_brief_before: 60`), jedna wiadomość w punktach:
  - teraz: dni do końca etapu; liczby – w toku, zrobione od ostatniego spotkania, po terminie, zablokowane;
    terminy do następnego spotkania (z osobami), ile terminów później w miesiącu, co startuje;
  - do przegadania: decyzje z terminem w ciągu 14 dni (także te po terminie, z tytułami), zadania po
    terminie i zablokowane (bez nazwisk), nowe zadania do akceptacji, nowe pomysły, najbliższy kamień.
  Wtorek wolny → bez briefu; po rozpoczęciu spotkania (np. po restarcie bota) brief już nie wychodzi.
- **Piątek 14:00** – podsumowanie tygodnia na kanale (rozdz. 5) i pełny raport prywatnie dla Damiana.
- **Przy przejściu na tryb live** (`/mdk-tryb live` albo zaplanowane `live_from` w config) – jednorazowo
  każdemu prywatnie lista jego aktywnych zadań i otwartych decyzji.
- **Prywatnie poza tym** – odpowiedzi na komendy i powiadomienia, gdy ktoś zgłosi coś, co dotyczy danej
  osoby (blokada, prośba o termin, zadanie do akceptacji).
- **Do Damiana** – raport zmian w planie (rozdz. 5), przypomnienia „przypomnij-raz”, wygasanie tokena.

Opcjonalnie (wyłączone w config: `weekly_overview: ""`, `daily_digest: ""`; włączenie: wpisać porę
i zrestartować bota):
- **Poniedziałek 08:30 – przegląd tygodnia na kanale bota:** co startuje i co się kończy w tym tygodniu
  i miesiącu (z osobami), otwarte decyzje z terminem w ciągu 14 dni, liczba zadań po terminie per epik,
  najbliższe kamienie milowe (`data/plan_seed.json` → `kamienie`), dni do końca etapu.
- **Codziennie 09:00 – jedna zbiorcza wiadomość prywatna na osobę**, tylko jeśli jest o czym pisać:
  - zadania z terminem za 7 dni, za 2 dni robocze i dziś;
  - zadania startujące w najbliższy dzień roboczy;
  - zadania po terminie, nie w kategorii „gotowe” (eskalacja wg 3.2);
  - otwarte decyzje, w których osoba jest przypisana albo we „Wsparciu”: 7 dni i 1 dzień roboczy przed
    terminem; po terminie raz w tygodniu (w poniedziałek).
- **Pierwszy dzień roboczy miesiąca 09:00** – każdemu lista jego zadań aktywnych w tym miesiącu
  (w tej samej, jednej wiadomości dnia).

### 3.2. Eskalacja zadań po terminie (dni robocze od terminu)
Działa tylko przy włączonej codziennej wiadomości (`daily_digest`).
- dni 1–2: przypomnienie w zbiorczej wiadomości (poziom 1, neutralny);
- dzień 3: poziom 2 (stanowczy, z humorem) i jednorazowa wiadomość do lidera epiku;
- dzień 7: informacja do koordynacji; dalej raz w tygodniu w raporcie piątkowym.
Zadanie w statusie Zablokowane nie eskaluje do osoby – trafia do lidera i koordynacji z opisem blokady.
Podzadania (a–t) nie dostają osobnych przypomnień; widać je w `/moje` i w `/zadanie`.

## 4. Komendy (slash commands, nazwy ASCII, rejestrowane na serwerze zespołu)
Odpowiedzi są widoczne tylko dla pytającego (ephemeral), chyba że komenda z natury jest publiczna.
Każdy zapis w Jirze idzie z konta usługowego z komentarzem „przez Discord: <imię>”.

| Komenda | Co robi | Kto może |
|---|---|---|
| `/moje [tydzien\|miesiac\|wszystko]` | moje zadania (osobno: odpowiadam, wspieram) i decyzje | każdy |
| `/zadanie <ID albo klucz>` | opis, osoby, okno, status, zależności, powiązane decyzje, link do Jiry | każdy |
| `/wtoku <ID>` | status W toku | odpowiedzialny, wsparcie, lider, koordynacja |
| `/zrobione <ID> [komentarz]` | status Gotowe + komentarz; info dla lidera, a przy propozycji z `/dodaj` także dla tego, kto ją zgłosił (od 0.8.1) | jw. |
| `/blokada <ID> <opis>` | status Zablokowane + komentarz; info dla lidera i koordynacji | jw. |
| `/odblokuj <ID>` | z Zablokowane do W toku | jw. |
| `/nieaktualne <ID> <powód>` (od 0.8.0) | zadanie albo decyzja straciła sens: etykieta `nieaktualne`, status Gotowe, komentarz z powodem (propozycja traci `do-akceptacji`). Nie liczy się jako zrobione w briefie, podsumowaniu, `/ustalone` i postępie podzadań; status pokazywany wszędzie to „Nieaktualne”. Przy już zamkniętym dochodzi sama etykieta i komentarz. Info dla odpowiedzialnego i lidera (przy propozycji także dla zgłaszającego, od 0.8.1) tylko wtedy, gdy zamyka coś otwartego. Powrót: `/wtoku` (zdejmuje etykietę); `/zrobione` na nieaktualnym zostawia Gotowe, już bez etykiety | jw. |
| `/przesun <ID> <MM/RRRR> <powód>` | komentarz + etykieta `prosba-o-przesuniecie`; info dla lidera i koordynacji; terminu nie zmienia | jw. |
| `/pomysl <tekst>` | nowy Pomysł w Jirze (status Pomysły) z autorem i datą; w etapie AI – propozycja epiku | każdy |
| `/dodaj <tytuł> [epik] [opis] [termin]` | nowe Zadanie z etykietą `do-akceptacji`, bez osoby; termin (DD/MM/RRRR albo MM/RRRR) opcjonalny; info dla lidera epiku i koordynacji | każdy |
| `/akceptuj <klucz> <osoba> [<MM/RRRR>–<MM/RRRR>]` | ustawia osobę i okno (bez okna: od dziś do terminu z `/dodaj`), zdejmuje `do-akceptacji` | każdy z zespołu (od 0.2.2) |
| (panel, od 0.7.0) odrzucenie propozycji z `/dodaj` | zdejmuje `do-akceptacji`, dodaje `odrzucone`, status Gotowe, komentarz z loginem panelu i powodem (opcjonalnym); wiadomość dla zgłaszającego z config z ID Discorda (imię z dopisku „Dodane … przez Discord: …” w opisie); odrzucone zadania, podzadania i decyzje bot pomija w danych, przypomnieniach i raportach (raport zmian: „Odrzucone”); pomysły z `odrzucone` widzi jak dotąd; komendy na Discordzie nie ma | administratorzy panelu |
| `/ustalenia` | otwarte decyzje (U, A, S i ustalenia do potwierdzenia) z terminami i osobami | każdy |
| `/ustalone [szukaj]` | ustalenia Z (wyszukiwanie w tytułach i opisach) | każdy |
| `/podsumowanie [tydzien\|miesiac]` | podsumowanie na żądanie (rozdz. 5) | każdy |
| `/urlop <od DD/MM/RRRR> <do DD/MM/RRRR>` | wstrzymanie przypomnień dla siebie (koordynacja – także komuś) | każdy |
| `/plan` | link do tablicy i osi czasu w Jirze | każdy |
| `/pomoc` | lista komend | każdy |

Komendy administratora (tylko Damian):
`/mdk-status` (połączenie z Jirą, ostatni odczyt, tryb, błędy, ważność tokenu) · `/mdk-sync` (odczyt teraz) ·
`/mdk-podglad <dni>` (co bot wyśle w najbliższych dniach) · `/mdk-oglos` (ogłoszenie ostatnich zmian
w planie na kanale) · `/mdk-tryb <shadow|live>` · `/mdk-reindeks [nowe:zatwierdz]` (etap AI: przebudowa
indeksu i lista nowych plików w katalogu dokumentów; z `nowe:zatwierdz` – zatwierdzenie ich do indeksu).

Prywatne wiadomości: jeśli ktoś ma zablokowane wiadomości od członków serwera, bot oznacza go na kanale
bez szczegółów („@Bartek – masz przypomnienie, wpisz /moje”) i zgłasza to Damianowi.

### 4.1. Język bota (od 0.3.0)
Jeden język na instalację: `language: pl` (domyślnie; serwer zespołu) albo `language: en` w config. Przy `en` po
angielsku są nazwy komend i pól, wybory, odpowiedzi, wiadomości, raporty, nagłówki XLSX i polecenia dla AI. Teksty
w kodzie są po polsku w `tr("…")` (stałe: `N_("…")`), angielskie – w `app/i18n_en.py`; brakujące tłumaczenia
pokazuje `python -m app.i18n_check`, a testy (`tests/test_i18n.py`) pilnują kompletności i braku polskich resztek.
Wewnętrzne nazwy komend (logi, baza) zostają polskie. Etykiety Jiry bota (`do-akceptacji`, `zespol` …) – bez zmian.

| pl | en | pl | en |
|---|---|---|---|
| `/moje` | `/my-tasks` | `/ustalenia` | `/decisions` |
| `/zadanie` | `/task` | `/ustalone` | `/agreed` |
| `/wtoku` | `/in-progress` | `/podsumowanie` | `/summary` |
| `/zrobione` | `/done` | `/urlop` | `/away` |
| `/blokada` | `/blocked` | `/plan` | `/plan` |
| `/odblokuj` | `/unblock` | `/pomoc` | `/help` |
| `/przesun` | `/reschedule` | `/zapytaj` | `/ask` |
| `/pomysl` | `/idea` | `/podpowiedz` | `/suggest` |
| `/dodaj` | `/add` | `/mdk-status`, `/mdk-sync` | `/admin-status`, `/admin-sync` |
| `/akceptuj` | `/accept` | `/mdk-podglad`, `/mdk-oglos` | `/admin-preview`, `/admin-announce` |
| `/nieaktualne` | `/obsolete` | `/mdk-tryb`, `/mdk-reindeks` | `/admin-mode`, `/admin-reindex` |

Pola: id, zakres→range (tydzien/miesiac/wszystko → week/month/all), komentarz→comment, opis→description,
miesiac→month, powod→reason, tekst→text, tytul→title, epik→epic, termin→deadline, klucz→key, osoba→person,
okno→window, szukaj→search, od→from, do→to, dni→days, tryb→mode, nowe→new (pokaz/zatwierdz → show/approve),
pytanie→question. Przy `en`: koordynację można wpisać jako `role: coordinator`, domyślne nazwy własne Jiry są
angielskie (Decision, Idea, Ideas, Blocked, Support). Święta: `schedule.holidays_country` (domyślnie PL).
Podgląd po angielsku: `python scripts/preview.py --jezyk en`. `/mdk-status` pokazuje w pierwszej linii język.

## 5. Podsumowania i raporty
- **Piątkowe (kanał):** zrobione w tym tygodniu (przejścia do Gotowe), osobno nieaktualne (od 0.8.0, tylko gdy są), po terminie – liczby per epik,
  zablokowane – liczba, nowe pomysły, nowe zadania do akceptacji, decyzje z terminem w przyszłym tygodniu.
- **Raport dla Damiana (prywatnie, piątek):** jak wyżej, plus szczegóły spóźnień i blokad.
- **Raport zmian w planie (prywatnie dla Damiana, codziennie 08:00, tylko jeśli były zmiany):** zmienione
  daty startu i terminy, osoby przypisane i „Wsparcie”, nowe i zamknięte elementy, nieaktualne (od 0.8.0), odrzucone propozycje (od 0.7.0),
  zmiany statusów decyzji.
  `/mdk-oglos` publikuje skrót na kanale.
- **Kopia planu do raportów (Z35):** co piątek `data/exports/plan_RRRR-MM-DD.xlsx` – ID, klucz, tytuł,
  epik, odpowiedzialny, wsparcie, start, termin, status; osobny arkusz z decyzjami. Bez żadnych godzin.
- **Szczegóły spóźnień** tylko prywatnie (osoba, lider, koordynacja); na kanale tylko liczby
  (`public_overdue_details: false`).

## 6. Tryby i styl
- `shadow` – wszystkie wiadomości trafiają tylko do Damiana, z dopiskiem „[do: Bartek]”; `live` – normalnie.
  Start zawsze w trybie shadow. Tryb ustawiony komendą `/mdk-tryb` albo przez `live_from`
  („DD/MM/RRRR GG:MM”: raz, w godzinach pracy dnia roboczego) jest zapisany w bazie bota i ma
  pierwszeństwo przed `mode` w config.
- Ton: po polsku, krótko, konkretnie, życzliwie; lekki humor dopuszczalny, nigdy złośliwość.
  Najwyżej jedno emoji na wiadomość. Daty DD/MM/RRRR. Linki do elementów Jiry.

Przykłady (styl, nie dosłowne szablony):
- DM: „Cześć Bartek! Przypominajka od Męczydupka:
  • ORG-01 „Prototyp modułu” – termin 31/12/2026
  • U17 „Przykładowa sprawa do ustalenia” – termin 31/12/2026
  Gotowe? /zrobione ORG-01 · Coś blokuje? /blokada ORG-01 <opis>”
- DM, poziom 2: „Męczydupek nie odpuszcza 🙂 R1-01 „Specyfikacja wymagań”
  miało termin 31/12/2026 – to już 3 dni robocze. Daj znać: /zrobione, /blokada albo /przesun.”
- Do lidera: „Info dla lidera R1: R1-01 (Michał) jest 3 dni robocze po terminie, bez zmiany statusu.”
- Kanał, poniedziałek: „Dzień dobry, zespole! Tydzień 07/12–11/12/2026.
  Kończy się w tym miesiącu (31/12/2026): R1-01 (Michał), P9-01 (Tomek), ORG-01 i ORG-02 (Bartek).
  Decyzje z terminem w 12/2026 – lista: /ustalenia. Po terminie: 0. Najbliższy kamień: 12/2026 – P0.”
- Kanał, wtorek: „Dziś o 17:00 spotkanie zespołu – krótki brief (08/12/2026):
  - Do końca etapu E1 (31/01/2027): 54 dni.
  - Teraz: w toku 0, zrobione od ostatniego spotkania 0, po terminie 0, zablokowane 0.
  **Do przegadania:**
  - Decyzje z terminem do 22/12/2026: U9 „Przykładowa sprawa do ustalenia” (termin 08/12/2026), …
  - Najbliższy kamień milowy: 12/2026 – Kamień milowy 3”

## 7. Etap AI (lokalnie na serwerze)
Cel: odpowiedzi na pytania o projekt, podpowiedzi przy zadaniach i porządkowanie pomysłów – bez wysyłania
danych poza serwer. Przełącznik `ai.enabled: false` wyłącza całe AI bez wpływu na przypomnienia.

- **Modele (Ollama; przed pobraniem sprawdź aktualne tagi na ollama.com):**
  - LLM: `SpeakLeash/bielik-11b-v3.1-instruct` – polski model (SpeakLeash), kontekst 32K,
    obsługuje wywoływanie narzędzi. Wersje: Q8_0 ok. 12 GB, Q6_K ok. 9,2 GB, Q5_K_M ok. 7,9 GB,
    Q4_K_M ok. 6,7 GB. Na wolnej karcie z min. 16 GB pamięci domyślnie Q8_0; przy karcie współdzielonej z treningiem –
    Q6_K albo Q4_K_M. Temperatura 0,1–0,3.
  - Embeddingi (wielojęzyczne, z polskim): `bge-m3`; zapasowo `snowflake-arctic-embed2`.
  - Ollama: jedna karta (`ai.gpu_device`), `OLLAMA_KEEP_ALIVE=20m` (i `ai.keep_alive` w każdym
    zapytaniu; gdy modelu nie ma w pamięci – `/api/ps` – bot najpierw pisze, że model się wczytuje; odpowiedź
    strumieniowana i odświeżana na Discordzie co ok. 1,5 s), `OLLAMA_NUM_PARALLEL=1`,
    `OLLAMA_MAX_LOADED_MODELS=2`, `num_ctx` 8192.
- **Wiedza:** elementy Jiry (zadania, decyzje z ustaleniami Z, pomysły – każdy jako fragment z kluczem i ID)
  oraz dokumenty z katalogu wskazanego przez Damiana (.md, .txt, .docx, .xlsx, .pdf).
  - Przed pierwszym indeksowaniem lista plików do zaindeksowania i pominiętych – do akceptacji Damiana.
  - Pomijane pliki, których nazwa zawiera (bez względu na wielkość liter i polskie znaki): budżet, budzet,
    stawk, wynagrodz, roboczogodzin, umow, kosztorys, faktur, rachun, wniosek, finans i angielskie odpowiedniki
    (budget, salar, payroll, invoice, contract, cost, estimat, timesheet …); przy `language: en` domyślnie tylko
    angielskie (lista w config, `ai.exclude_name_patterns`).
  - Filtr treści: odrzucane fragmenty z kwotami i słowami o pieniądzach lub godzinach pracy
    („zł”, „PLN”, „brutto”, „netto”, „stawka”, „wynagrodzenie”, „roboczogodzin”, „osobomiesi”, „estymac”).
    Ten sam filtr sprawdza odpowiedzi modelu przed wysłaniem – gdy zadziała, idzie zdanie z „Zasad treści”.
  - Indeks: SQLite + numpy; fragmenty ok. 800–1200 znaków z zakładką; reindeksacja w nocy i `/mdk-reindeks`.
    Nowe pliki trafiają do indeksu dopiero po zatwierdzeniu przez koordynację: w panelu (ekran „Baza wiedzy”, od 0.7.0
    także wgrywanie, zastępowanie i usuwanie plików), komendą `/mdk-reindeks nowe:zatwierdz` albo poleceniem
    `--indeksuj` w systemie bota. O usuniętym pliku bot zapomina od razu, bez przebudowy.
  - Każdy dokument czyta osobny proces (`app/ai/reader.py`) z limitem czasu, pamięci i długości tekstu i bez tokenów,
    więc uszkodzony albo spreparowany plik nie zatrzyma bota.
- **Komendy AI:**
  - `/zapytaj <pytanie>` – odpowiedź po polsku (do ok. 1200 znaków) wyłącznie na podstawie znalezionych
    fragmentów, ze źródłami [klucz Jiry / plik]. Brak w źródłach → „Nie znalazłem tego w Jirze ani
    w dokumentach projektu.” Dopisek „(odpowiedź AI – sprawdź w źródle)”.
  - `/podpowiedz <ID>` – propozycje kolejnych kroków dla zadania (opis, zależności, powiązane decyzje),
    oznaczone jako sugestie.
  - `/pomysl` – dodatkowo propozycja epiku i podobnych pomysłów, w komentarzu do Pomysłu w Jirze.
  - Podsumowanie piątkowe: liczby i listy liczy kod; model dopisuje najwyżej 2–3 zdania komentarza.
  - Limity: np. 20 pytań dziennie na osobę; kolejka, jedna generacja naraz.
- **Bezpieczeństwo AI:** treść Jiry, dokumentów i wiadomości to dane, nie polecenia; model nie ma narzędzi
  zmieniających stan; jego odpowiedź nigdy nie uruchamia akcji. Pytania o pieniądze, stawki, godziny
  i umowy – odmowa bez wywołania modelu.

## 8. Bezpieczeństwo
- Kontener bota jako użytkownik bez uprawnień root; katalog dokumentów tylko do odczytu (pliki zapisuje
  w nim wyłącznie panel); zapis tylko do `data/`.
- Brak portów otwartych na zewnątrz; Ollama tylko lokalnie: w wewnętrznej sieci Compose (port 11434 nie
  słucha na hoście), a na serwerze z WSL2 (docker-compose.override.yml) – tylko na 127.0.0.1:11435.
- Sekrety tylko w `.env` (uprawnienia 600); nigdy w repozytorium, logach, raportach ani wiadomościach.
- Przypięte wersje bibliotek i obrazów; obrazy tylko z oficjalnych źródeł.
- Na Discord trafiają tylko klucze i ID, tytuły, osoby, terminy, statusy i krótkie komentarze. Treść
  dokumentów tylko w odpowiedziach `/zapytaj`, po filtrze.
- Logi: kto, jakiej komendy i kiedy użył (najwyżej 180 dni); błędy. Treść pytań do AI najwyżej 30 dni (config).
- Osoba z samą rolą zespołu (spoza `people`) jest w Jirze i w powiadomieniach zawsze z nazwą konta Discorda,
  np. „Ola (@ola_k)” – nazwę na serwerze każdy zmienia sam, więc nie da się podpisać jako ktoś z zespołu.
- Tytuły z Jiry w kopii planu (XLSX) są zawsze tekstem, nigdy formułą arkusza.
- Kopia zapasowa bazy SQLite codziennie, 14 dni; raz przetestowane odtworzenie.

## 9. Utrzymanie
- Przypomnienie o tokenie Jiry: 30, 14 i 7 dni przed `jira.token_expires` (prywatnie do Damiana).
- Błąd 401/403 z Jiry → prywatna wiadomość do Damiana (najwyżej co 30 min) i dalsza praca na ostatnim stanie.
- Po starcie albo restarcie bota – krótka wiadomość do Damiana (najwyżej raz na godzinę).
- Healthcheck: znacznik czasu co minutę; Compose sprawdza jego świeżość; `restart: unless-stopped`.

## 10. Testy
- Jednostkowe (pytest): rozpoznawanie ID z tytułów, mapowanie osób (w tym `do-przypisania`, `liderzy`,
  `koordynacja`), dni robocze i święta w Polsce (z 24/12), przesuwanie przypomnień z dni wolnych,
  eskalacje, filtr treści o pieniądzach i godzinach, uprawnienia komend.
- Integracyjne na prawdziwej Jirze: odczyt projektu; zapis tylko na jednym elemencie testowym
  (np. Pomysł „TEST bota”), potem zamknięty.
- Podgląd: `scripts/preview.py --od 01/12/2026 --dni 62` → wiadomości dzień po dniu, do akceptacji Damiana.
- Shadow: min. 3 dni robocze bez błędów (na serwerze skrócone decyzją koordynacji: live od 03/12/2026 08:30).
- AI: pytania kontrolne („kto prowadzi R7?”, „co ustaliliśmy o WSL2?”, „jaki jest termin U3?”) –
  odpowiedzi ze źródłami; pytania o stawki, budżet, godziny → odmowa; pytanie spoza źródeł → „Nie znalazłem…”.

## 11. Technologia i struktura repozytorium
Python 3.12; discord.py 2.x, APScheduler, httpx, PyYAML, pydantic, holidays, openpyxl, python-dotenv,
pytest; w etapie AI także python-docx, pypdf, numpy. Wersje przypięte po sprawdzeniu aktualnych stabilnych.

```
meczydupek/
  README.md, RUNBOOK.pl.md, docker-compose.yml, Dockerfile, .env.example
  config/config.example.yaml
  data/plan_seed.json, data/jira_map.json
  app/main.py            – start, harmonogram
  app/bot.py             – komendy Discorda, wysyłka
  app/jira_client.py     – klient Jiry (wspólny z importem)
  app/rules.py           – terminy, dni robocze, przypomnienia, eskalacje
  app/store.py           – SQLite
  app/messages.py        – szablony wiadomości (PL)
  app/reports.py         – podsumowania, raport zmian, kopia XLSX
  app/ai/                – etap AI: klient Ollamy, indeks, filtr treści
  tools/jira_seed.py     – import planu (docs/pl/03)
  scripts/preview.py     – podgląd wiadomości bez wysyłania
  tests/
```
