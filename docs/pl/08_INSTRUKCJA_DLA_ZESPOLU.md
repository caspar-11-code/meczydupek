# Męczydupek (MTB) – instrukcja dla zespołu

Bot zadań i terminów zespołu PROJ · wersja 0.8.1 · stan na 26/12/2026

## W skrócie

- Bot działa na Discordzie, na kanale **#męczydupek-exe**. Pilnuje zadań i terminów z Jiry
  (projekt PROJ) i odpowiada na komendy.
- Komendy wpisujesz na kanale bota – **odpowiedź widzisz tylko Ty**.
- Zmiany zrobione przez bota trafiają do Jiry z konta bota, z dopiskiem „przez Discord:” i imieniem osoby.
- Bot działa tylko dla zespołu projektu (rola `zespol` na Discordzie).
- AI działa lokalnie na serwerze zespołu – pytania i dane projektu nie wychodzą na zewnątrz.
- Bot zajmuje się tylko zadaniami i terminami. Godzinami, budżetem ani umowami się nie zajmuje – na takie
  pytania odpowiada: „Tym się nie zajmuję – pilnuję tylko zadań i terminów.”

## Kiedy bot pisze sam

| Kiedy | Co | Gdzie |
|---|---|---|
| wtorek 16:00 | krótki brief przed spotkaniem zespołu o 17:00: co teraz, co przegadać | kanał |
| piątek 14:00 | podsumowanie tygodnia | kanał |
| na start (przejście w tryb normalny) | jednorazowo lista Twoich otwartych zadań i decyzji | prywatnie |
| gdy ktoś zgłosi coś, co Cię dotyczy | np. blokada w Twoim rezultacie, prośba o inny termin, nowe zadanie do akceptacji albo dla Ciebie | prywatnie |

- Tylko w dni robocze (bez świąt w Polsce), w godzinach 08:00–18:00.
- Codziennych przypominajek nie ma – swoje zadania sprawdzasz komendą `/moje`.
- Na kanale przy spóźnieniach i blokadach są tylko liczby, bez nazwisk.

## Jak wskazać zadanie

- ID z planu: `R1-02`, `U3`, `Z33`, `A1`, `S6` – albo klucz z Jiry, np. `PROJ-12`.
- Po wpisaniu komendy Discord pokazuje pole `id` – zacznij pisać, a bot podpowie pasujące zadania.

## Komendy

### Moje zadania i szczegóły

- **`/moje`** – Twoje pozycje w tym miesiącu: *Odpowiadasz*, *Podzadania*, *Wspierasz*, *Decyzje*.
  Pozycje po terminie są oznaczone. Zakres: `tydzien`, `miesiac` (domyślnie) albo `wszystko`.
  Przykład: `/moje zakres:tydzien`
- **`/zadanie <id>`** – status, osoby, okno (start – termin), etykiety, zależności (od czego zależy,
  co blokuje), powiązane decyzje, podzadania i opis.
- **`/plan`** – linki do tablicy i osi czasu w Jirze.

### Zmiana statusu (zadania, podzadania, decyzje)

Zmienić może: osoba odpowiedzialna, wsparcie, lider rezultatu albo koordynacja.

- **`/wtoku <id>`** – status *W toku*.
- **`/zrobione <id> [komentarz]`** – status *Gotowe*, komentarz trafia do Jiry; lider dostaje informację, a przy propozycji także ten, kto
  ją zgłosił.
  Przykład: `/zrobione id:R1-01 komentarz:tabela kart w DOKUMENTACJA ROBOCZA`
- **`/blokada <id> <opis>`** – status *Zablokowane*, opis w komentarzu; lider i koordynacja dostają informację.
- **`/odblokuj <id>`** – z *Zablokowane* z powrotem na *W toku*.
- **`/nieaktualne <id> <powód>`** – gdy zadanie albo decyzja straciła sens i nie będzie robiona: zamyka ją z etykietą
  `nieaktualne`, a powód zapisuje w komentarzu. Nie liczy się jako zrobiona; w podsumowaniu tygodnia jest osobno.
  Pomyłka albo sprawa wraca? `/wtoku <id>`.
  Przykład: `/nieaktualne id:PROJ-170 powod:zastąpione innym zadaniem`

### Termin

- **`/przesun <id> <MM/RRRR> <powód>`** – prośba o inny termin: komentarz w Jirze i etykieta
  `prosba-o-przesuniecie`, a lider i koordynacja dostają informację. Termin w Jirze się nie zmienia –
  zmienia go lider rezultatu albo koordynacja.
  Przykład: `/przesun id:R4-04 miesiac:04/2027 powod:czekamy na specyfikację od partnera`

### Nowe rzeczy

- **`/pomysl <tekst>`** – pomysł prosto do Jiry (kolumna *Pomysły*), z autorem i datą. AI może dopisać
  w komentarzu podpowiedź do sprawdzenia. Pomysł zamienia na zadanie albo zamyka lider lub koordynacja.
- **`/dodaj <tytuł> [epik] [opis] [termin]`** – nowe zadanie z etykietą `do-akceptacji`, bez osoby; epik (np. R3, ORG)
  można zostawić puste, termin – DD/MM/RRRR albo MM/RRRR;
  lider epiku i koordynacja dostają informację.
- **`/akceptuj <klucz> <osoba> [MM/RRRR–MM/RRRR]`** – każdy z zespołu: ustawia osobę i okno nowego zadania (bez okna:
  od dziś do terminu z `/dodaj`), zdejmuje `do-akceptacji`; osoba dostaje informację. Propozycję może też odrzucić
  administrator w panelu – wtedy zgłaszający z konfiguracji bota dostaje wiadomość (z powodem, jeśli go podano),
  a zadanie zostaje w Jirze zamknięte z etykietą `odrzucone`.
  Przykład: `/akceptuj klucz:PROJ-170 osoba:Michał okno:02/2027–03/2027`

### Decyzje i podsumowania

- **`/ustalenia`** – otwarte decyzje z terminami i osobami: U – do ustalenia w zespole, A – do uzgodnienia
  z partnerem, S – do sprawdzenia, Z – ustalenia do potwierdzenia.
- **`/ustalone [szukaj]`** – co już ustaliliśmy (zamknięte decyzje); szukanie po słowie w tytułach
  i opisach. Przykład: `/ustalone szukaj:WSL2`
- **`/podsumowanie [tydzien|miesiac]`** – podsumowanie na żądanie.

### Urlop

- **`/urlop <od> <do>`** – daty w formacie DD/MM/RRRR; bot wstrzymuje przypomnienia do Ciebie na ten czas.
  Koordynacja może ustawić urlop komuś innemu. Przykład: `/urlop od:21/12/2026 do:02/01/2027`

### AI – pytania o projekt

- **`/zapytaj <pytanie>`** – odpowiedź na podstawie Jiry i dokumentów projektu, ze źródłami (klucz Jiry albo
  nazwa pliku) i dopiskiem „odpowiedź AI – sprawdź w źródle”. Gdy w źródłach nic nie ma, bot pisze:
  „Nie znalazłem tego w Jirze ani w dokumentach projektu.”
- **`/podpowiedz <id>`** – propozycje kolejnych kroków dla zadania (sugestie do sprawdzenia).
- **Szybkość:** odpowiedź pojawia się w trakcie pisania. Gdy model musi się wczytać do pamięci karty graficznej,
  bot od razu o tym informuje.
- **Jira a bot:** bot czyta Jirę co 10 minut; zmiany z komend bota widzi od razu. Wiedza AI o Jirze odświeża się
  co noc.
- **Co wie AI:** zadania, decyzje (z ustaleniami), pomysły i epiki z Jiry (odświeżane co noc) oraz
  zatwierdzone dokumenty projektu z katalogu `dokumenty` (notatki, specyfikacje, wymagania).
- **Najlepiej działają konkretne pytania**, np. „kto prowadzi R7?”, „jaki jest termin U3?”, „co
  ustaliliśmy o WSL2?”, „jakie wersje PyTorch i CUDA są przewidziane?”.
- Pierwsza odpowiedź po przerwie (20 minut bez pytań) trwa do ok. minuty (model się wczytuje), kolejne – kilka do
  kilkunastu sekund.
- Limit: 20 pytań dziennie na osobę. AI niczego nie zmienia w Jirze – tylko odpowiada.

### Pomoc

- **`/pomoc`** – lista komend.

## Zasady pracy w Jirze

- Status swojego zadania zmieniasz sam – w Jirze albo komendą bota.
- Datę startu, termin i osobę przypisaną zmienia lider rezultatu albo koordynacja.
- Nowe zadanie: lider dodaje je w Jirze albo ktokolwiek przez `/dodaj` (wtedy czeka, aż ktoś z zespołu da `/akceptuj`).
- Pomysły trafiają do kolumny *Pomysły*.
- Decyzje: wynik zapisujemy w komentarzu i przenosimy do *Gotowe*; nowe ustalenie to kolejny numer Z.
- Tablica w Jirze: <https://<strona>.atlassian.net/jira/software/projects/PROJ/boards/1>
  (filtry: „Moje otwarte”, „W tym miesiącu”, „Otwarte decyzje”).

## Gdy coś nie działa

- **„Ten bot działa tylko dla zespołu projektu”** – poproś koordynację o rolę `zespol`.
- **Nie dostajesz wiadomości prywatnych** – w ustawieniach prywatności serwera włącz wiadomości
  bezpośrednie od członków serwera. Bez tego bot oznaczy Cię na kanale („masz przypomnienie, wpisz /moje”).
- **„AI jest chwilowo niedostępne”** – spróbuj za kilka minut; karta GPU bywa zajęta obliczeniami.
- **Dane się nie zgadzają** – sprawdź w Jirze; bot pokazuje stan z ostatniego odczytu Jiry. Daj znać
  koordynacji.
- **Bot milczy** – napisz do koordynacji (administrator bota).
