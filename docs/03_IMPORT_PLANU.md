# Import planu do Jiry – tools/jira_seed.py

## Wejście
- `data/plan_seed.json` (struktura niżej), `config/config.yaml`, `.env` (JIRA_TOKEN).
- Python 3.12, biblioteki: httpx (albo requests), PyYAML, python-dotenv. Działa na Windows i Linuksie.

## Struktura plan_seed.json
- `meta`, `osoby`, `liderzy`, `etapy`, `kamienie`
- `epiki[]`: klucz_planu, tytul, opis, przypisany, start, termin, etykiety
- `zadania[]`: id, epik, tytul, opis, odpowiedzialni, przypisany, wsparcie, start, termin, etykiety,
  zalezy_od, blokuje, sprawy, wariant, status
- `podzadania[]`: id (np. „P8-01/a”), rodzic, tytul, opis, przypisany, etykiety, status
- `decyzje[]`: id, rodzaj (Z/U/A/S), tytul, opis, status, etykiety, termin, przypisany, wsparcie, osoby, dotyczy
- `pomysly[]`: tytul, opis, status
- `powiazania`: `blokuje` – pary [poprzednik, następnik]; `powiazane` – pary [decyzja, zadanie]

Daty w polach: RRRR-MM-DD; w opisach: DD/MM/RRRR. Imiona → accountId z config (`people.<imię>.jira_account_id`).
„koordynacja” nigdy nie jest osobą przypisaną ani wsparciem w polu Jiry – tylko etykieta.

## Działanie
1. **Odkrycie konfiguracji (tylko odczyt):** projekt PROJ, typy pracy (ID), statusy i przejścia, pola
   (data startu, „Wsparcie”), typy powiązań („Blocks”, „Relates”). Gdy czegoś brakuje – stop
   z czytelnym komunikatem, co poprawić w Jirze.
2. **Kolejność tworzenia:** epiki → zadania (rodzic = epik) → podzadania (rodzic = zadanie) → decyzje
   (rodzic = epik DEC) → pomysły → powiązania → statusy (przejścia do W toku, Gotowe, Pomysły wg pola
   `status`).
3. **Opis** w formacie ADF (Atlassian Document Format): każda linia tekstu jako akapit.
4. **Idempotencja:** przed utworzeniem szukaj w projekcie elementu z tym samym ID na początku tytułu
   (oraz w `data/jira_map.json`). Istnieje → pomiń, nie nadpisuj zmian zespołu. Powiązania – tylko brakujące.
5. **Tryby:**
   - `--dry-run` (domyślny) – raport, co powstanie, bez zapisu;
   - `--utworz` – tworzy brakujące elementy i powiązania;
   - `--osoby` – uzupełnia osobę przypisaną i „Wsparcie” tam, gdzie są puste (po dołączeniu zespołu);
   - `--sprawdz` – porównuje Jirę z planem i wypisuje różnice, bez zapisu;
   - `--aktualizuj` (najpierw z `--dry-run`) – po zmianach w planie (np. po spotkaniu zespołu): tworzy nowe
     elementy (osoby dochodzą edycją bez e-maili), ustawia statusy, etykiety bota, osoby, terminy, dodaje
     komentarz z ustaleniem (pole „ustalenie” w planie: tekst albo lista tekstów z kolejnych spotkań – każdy
     to osobny komentarz, dodawany raz) i brakujące powiązania. Tytułów i opisów nie zmienia;
   - `--przejmij ID=KLUCZ …` (najpierw z `--dry-run`) – element założony ręcznie w Jirze staje się pozycją
     planu (np. `ORG-07=PROJ-166`): mapowanie, tytuł, typ i element nadrzędny jak w planie, opis tylko wtedy,
     gdy w Jirze jest pusty. Potem `--aktualizuj` uzupełnia resztę.
6. **Nigdy nie usuwa** elementów ani powiązań.
7. **Kierunek „Blocks”:** przed masowym tworzeniem utwórz jedną parę (R1-01 → R1-02) i sprawdź w Jirze,
   że R1-01 „blokuje” R1-02. Dopiero potem reszta.
8. **Limity API:** ok. 150 elementów i ok. 200 powiązań – tworzenie po kolei, ponawianie przy 429
   z odczekaniem (nagłówek Retry-After).
9. **Wynik:** `data/jira_map.json` (ID planu → klucz Jiry) i raport `data/import_raport.txt`.

## Oczekiwane liczby
Stan po spotkaniu zespołu 02/12/2026: epiki 12 · zadania 59 (55 + ORG-05, ORG-06, R1-08, R3-08) · podzadania 20 ·
decyzje 65 (38 Z, w tym Z8 i Z32 w toku; 27 spraw U/A/S, z czego 8 zamkniętych 02/12/2026) · pomysły 6 ·
powiązania „blokuje” 87 · „powiązane” 130.

## Uwagi
- Nazwy typów i statusów systemowych zależą od języka (np. „Task”/„Zadanie”, „Done”/„Gotowe”) – mapuj
  po ID i kategorii statusu. Nazwy własne „Decyzja”, „Pomysł”, „Pomysły”, „Zablokowane” są stałe.
- Wyszukiwanie: aktualny endpoint `/rest/api/3/search/jql` (stary `/rest/api/3/search` jest wycofywany –
  sprawdź w dokumentacji Atlassiana).
- Pole daty startu w projekcie zarządzanym przez zespół wykryj po nazwie („Start date” / „Data rozpoczęcia”);
  przy wątpliwościach pokaż Damianowi listę pól.
- Podzadanie „c)” pod R5-04 – Franek (U11 ustalona 02/12/2026: R5-04 Franek, wsparcie Tomek).
- Skrypt zostaje w repozytorium; bot korzysta z tego samego klienta Jiry.
