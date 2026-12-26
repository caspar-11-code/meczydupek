# Jira – struktura projektu PROJ

## Strona i plan
- Jira Cloud, plan Free: do 10 użytkowników, 2 GB na pliki. Uprawnienia na planie Free są uproszczone
  (w praktyce każdy może edytować wszystko), a powiadomienia mailowe ograniczone. Dlatego przypomina bot,
  a każdą zmianę dat i osób bot raportuje koordynacji.
- W nowym interfejsie Jira mówi „przestrzeń” zamiast „projekt”, „element pracy” zamiast „zgłoszenie”
  i „typ pracy” zamiast „typ zgłoszenia” – to te same rzeczy.

## Projekt
- Nazwa: PROJ – projekt przykładowy · klucz: PROJ · szablon: Kanban · zarządzany przez zespół.
- Opis projektu: „Zadania zespołu projektu. Stan wyjściowy:
  plan z 27/11/2026. Przypomnienia i podsumowania: bot Męczydupek na Discordzie.”
- Funkcje: oś czasu – tak; zależności na osi czasu – tak (jeśli dostępne); backlog – nie;
  szacowanie (story pointy) – nie; śledzenie czasu – nie.

## Typy pracy
| Typ | Do czego | Rodzic |
|---|---|---|
| Epik | rezultat albo grupa zadań | – |
| Zadanie | zadanie z planu (R1-01 … PR-04) albo nowe, dodane przez zespół | epik |
| Podzadanie | punkt listy a–t (poprawki zgłoszone przez użytkowników) | zadanie |
| Decyzja | ustalenie (Z) albo sprawa otwarta: U – do ustalenia w zespole, A – do uzgodnienia z partnerem, S – do sprawdzenia | epik „Ustalenia i sprawy do ustalenia” |
| Pomysł | propozycja na później; z komendy /pomysl albo ręcznie | – |

## Statusy i kolumny (jeden przepływ dla wszystkich typów)
| Status | Kategoria | Znaczenie |
|---|---|---|
| Pomysły | do zrobienia | pomysł czeka na przegląd (lider albo koordynacja) |
| Do zrobienia | do zrobienia | zaplanowane, jeszcze nie zaczęte |
| W toku | w toku | trwa; dla decyzji: w trakcie ustalania albo czeka na potwierdzenie |
| Zablokowane | w toku | coś blokuje – opis w komentarzu |
| Gotowe | gotowe | zrobione; dla decyzji: ustalone |

## Pola
- **Tytuł** zaczyna się od ID z planu („R1-02 …”, „U3 …”, „Z33 …”, podzadania: „a) …”). ID nie zmieniamy.
- **Osoba przypisana** = odpowiedzialny. Zostaje pusta, gdy:
  - w planie są dwie osoby do wyboru – etykieta `do-przypisania` (R5-04, R6-04; patrz U11),
  - odpowiadają liderzy razem – etykieta `liderzy` (PR-01, PR-03, PR-04),
  - sprawa całego zespołu – etykieta `zespol` (od 29/11/2026 koordynacja nie ma zadań; dawne
    pozycje „koordynacji” przypomina bot całemu zespołowi).
- **Wsparcie** – osoby wspierające (pole typu „osoby”, wiele).
- **Data startu i termin** – okno zadania: pierwszy i ostatni dzień miesiąca z planu.
- **Etykiety**:
  - etapy: `etap-E1`, `etap-E2`, `etap-E3`, `przedluzenie` (wszystkie, w które wchodzi okno);
  - kto: `liderzy`, `zespol`, `do-przypisania` (`koordynacja` nieużywana od 29/11/2026);
  - `przypomnij-raz`: zadanie tylko „leży” w Jirze – bez przypomnień i przeglądów; jedno przypomnienie
    koordynacji w pierwszy dzień roboczy miesiąca przed miesiącem terminu (ORG-05);
  - decyzje: `ustalone`, `do-potwierdzenia`, `do-ustalenia`, `partner`, `do-sprawdzenia`;
  - lista a–t: `kolejnosc-1` (najpierw), `kolejnosc-2` (potem);
  - z bota: `do-akceptacji` (nowe zadanie czeka na `/akceptuj`), `prosba-o-przesuniecie`, `odrzucone` (pomysł zamknięty
    bez zadania; od 0.7.0 także propozycja z `/dodaj` odrzucona w panelu – takiego zadania bot już nie pokazuje), `nieaktualne` (od 0.8.0: zadanie albo decyzja, która
    straciła sens: Gotowe z tą etykietą i powodem w komentarzu; bot nie liczy jej jako zrobionej).
- **Opis** – treść z planu i linijka „Z planu z 27/11/2026: …” (stan wyjściowy, do porównań).
- **Powiązania** – „blokuje”: zależności z planu (poprzednik blokuje następnika); „powiązane”: decyzja ↔ zadanie.
- **Nie używamy**: szacowania, story pointów, śledzenia czasu. Priorytet zostaje domyślny.

## Epiki
| Klucz planu | Tytuł | Osoba przypisana (lider) |
|---|---|---|
| R1 | R1 Obszar prac 1 | Bartek |
| R2 | R2 Obszar prac 2 | Tomek |
| R3 | R3 Obszar prac 3 | Bartek |
| R4 | R4 Obszar prac 4 | Michał |
| R5 | R5 Obszar prac 5 | Michał |
| R6 | R6 Obszar prac 6 | Michał |
| R7 | R7 Obszar prac 7 | Bartek |
| P8 | Pkt 8 Poprawki zgłoszone przez użytkowników | Franek |
| P9 | Pkt 9 Porządki w kodzie | Tomek |
| ORG | ORG Zadania organizacyjne | Bartek |
| PR | PR Prace w przedłużeniu (wariant do 11/2027) | – (liderzy razem) |
| DEC | Ustalenia i sprawy do ustalenia | – (koordynacja) |

Daty epików = od najwcześniejszego startu do najpóźniejszego terminu ich zadań (DEC bez dat).

## Co jest w Jirze z planu
- Epiki, zadania, podzadania, decyzje (Z, U, A, S), pomysły i powiązania z `data/plan_seed.json`
  (w tym repozytorium – przykładowy plan z fikcyjnymi danymi).
- Zmiany planu nanosi `tools/jira_seed.py --aktualizuj` (najpierw `--dry-run`; edycje bez e-maili).

## Zasady dla zespołu (zatwierdzone 29/11/2026)
- Status swojego zadania zmienia odpowiedzialny – w Jirze albo komendą bota.
- Datę startu, termin i osobę przypisaną zmienia lider rezultatu albo koordynacja. Bot raportuje każdą
  taką zmianę koordynacji.
- Nowe zadanie: lider dodaje je w Jirze albo ktokolwiek przez bota (`/dodaj`) – wtedy trafia z etykietą
  `do-akceptacji`, a osobę i okno ustala ktoś z zespołu (`/akceptuj`). Propozycję, której nie bierzemy, administrator
  odrzuca w panelu: bot zamyka ją (Gotowe + `odrzucone`, komentarz z loginem i powodem, jeśli go podano), nic nie usuwa,
  a zgłaszający z konfiguracji bota (z ID konta Discorda) dostaje wiadomość. Od 0.8.1 dostaje ją też, gdy propozycję zamknięto od razu jako Gotowe albo nieaktualną. Powrót propozycji: w Jirze zdjąć `odrzucone`, dodać `do-akceptacji` i przenieść zadanie do Do zrobienia.
- Zadanie albo decyzja straciła sens (od 0.8.0): `/nieaktualne <ID> <powód>` albo „Oznacz jako nieaktualne” w panelu.
  Wprost w Jirze: etykieta `nieaktualne`, status Gotowe i powód w komentarzu. Powrót: `/wtoku <ID>`, a w Jirze zdjąć
  etykietę i przenieść do W toku. Na otwartym zadaniu sama etykieta nic nie zmienia.
- Pomysły trafiają do kolumny Pomysły; lider albo koordynacja zamienia pomysł na zadanie albo zamyka go
  (Gotowe + `odrzucone`).
- Decyzje: wynik zapisujemy w komentarzu i przenosimy do Gotowe. Nowe ustalenie = nowa Decyzja
  z kolejnym numerem (Z36, Z37…), nowa sprawa = kolejny numer U.

## Filtry (zapisane i udostępnione zespołowi)
Nazwy typów, statusów i pól w JQL zależą od języka interfejsu – przy tworzeniu filtrów sprawdź je w Jirze.
- Moje otwarte: `project = PROJ AND (assignee = currentUser() OR Wsparcie = currentUser()) AND statusCategory != Done ORDER BY duedate`
- W tym miesiącu: `project = PROJ AND type = Zadanie AND statusCategory != Done AND "Start date" <= endOfMonth() AND duedate >= startOfMonth() ORDER BY duedate`
- Po terminie: `project = PROJ AND statusCategory != Done AND duedate < startOfDay() ORDER BY duedate`
- Otwarte decyzje: `project = PROJ AND type = Decyzja AND statusCategory != Done ORDER BY duedate`
- Ustalenia: `project = PROJ AND type = Decyzja AND labels = ustalone ORDER BY key`
- Zablokowane: `project = PROJ AND status = Zablokowane`
- Pomysły: `project = PROJ AND status = Pomysły ORDER BY created DESC`

## Konto usługowe i token
- Konto: „Męczydupek” (Atlassian Administration → Katalog → Konta usługowe). Organizacja ma 5 darmowych
  kont usługowych; nie zajmują miejsca użytkownika i nie logują się do interfejsu.
- Dostęp: aplikacja Jira i członkostwo w projekcie PROJ.
- Token: z zakresami, ważność maks. 365 dni. Potrzebne uprawnienia: odczyt i zapis elementów pracy
  (z komentarzami i powiązaniami), odczyt użytkowników, odczyt konfiguracji projektu i pól.
  Zakresy klasyczne: `read:jira-work`, `write:jira-work`, `read:jira-user`. Jeśli formularz pokazuje
  tylko zakresy szczegółowe – wybierz odpowiedniki; brakujące wyjdą przy teście połączenia.
- Adres API dla tokenu konta usługowego: `https://api.atlassian.com/ex/jira/{cloudId}/rest/api/3/…`,
  nagłówek `Authorization: Bearer <token>`. cloudId: `https://<strona>.atlassian.net/_edge/tenant_info`.
- Data wygaśnięcia → `jira.token_expires` w config; bot przypomina koordynacji 30, 14 i 7 dni wcześniej.
