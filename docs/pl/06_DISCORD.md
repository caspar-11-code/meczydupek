# Bot na Discordzie – zakładanie

Robi administrator bota (Damian) w przeglądarce. Token kopiuje tylko on.

1. **Aplikacja:** Discord Developer Portal → New Application → nazwa „Męczydupek”. Nazwa użytkownika bota
   od 02/12/2026: „Męczydupek (MTB)”.
2. **Bot:** zakładka Bot – nazwa i awatar (`docs/img/bot-avatar.png`; od 0.6.0 także
   z panelu, ekran „Wygląd”: cztery ikony do wyboru); „Reset Token” → token od razu do menedżera haseł i do `.env`
   (DISCORD_TOKEN). Wyłącz „Public Bot” (nikt poza Damianem nie doda bota gdzie indziej).
3. **Uprzywilejowane intencje** (Presence, Server Members, Message Content) – zostają wyłączone. Bot ich
   nie potrzebuje: działa na komendach slash i wiadomościach prywatnych, a osoby zna z ID w config.
4. **Zaproszenie:** OAuth2 → URL Generator → zakresy `bot` i `applications.commands`; uprawnienia bota:
   View Channels, Send Messages, Embed Links, Read Message History. Bez uprawnień administratora
   i bez @everyone. Otwórz wygenerowany link i dodaj bota do serwera zespołu.
5. **Kanał bota:** utwórz kanał (np. #terminy) i daj botowi dostęp.
6. **ID do config:** Ustawienia użytkownika → Zaawansowane → Tryb dewelopera; prawy klik → „Kopiuj ID”
   dla serwera, kanału oraz osób (Damian, Bartek, Michał, Tomek, Franek).
7. **Komendy** bot rejestruje na serwerze zespołu (od razu widoczne), nie globalnie.
8. **Wiadomości prywatne:** bot pisze do osób, z którymi dzieli serwer. Jeśli ktoś ma wyłączone wiadomości
   od członków serwera, bot oznacza go na kanale bez szczegółów i zgłasza to Damianowi.
