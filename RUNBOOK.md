# AssPainer – runbook (operations)

**[Polski](RUNBOOK.pl.md)** · [Documentation](docs/README.md) · Installation: [docs/en/09-deployment.md](docs/en/09-deployment.md)

Day-to-day operation of a running bot. Commands are shown as `docker compose …`, run in the bot folder. On a Windows
server with WSL2, prefix every one of them: `wsl -d meczydupek -u root --cd C:\meczydupek_EXE -- docker compose …`.
To start or stop everything there, double-click `START_BOT--en.bat` or `STOP_BOT--en.bat`
([step by step](START_STOP_GUIDE--en.txt)).

## Health and logs

| What | How |
|---|---|
| state | `docker compose --profile ai ps` (bot healthy = `healthy`), or `/admin-status` on Discord |
| logs | `docker compose logs --since 24h bot`; full logs in `data/logs/` |
| after editing `config.yaml` | nothing: the bot reloads it within 30 s (log: "Konfiguracja przeładowana bez restartu"). A few keys need `docker compose restart bot` – the log and the [admin panel](#admin-panel) list them |
| restart | `docker compose restart bot` |
| restart after editing `.env` | `docker compose up -d --force-recreate bot` |
| stop / start everything | `docker compose --profile ai stop` / `docker compose --profile ai up -d` |
| read Jira now | `/admin-sync` |
| what will be sent | `/admin-preview days:14` |

The healthcheck watches a heartbeat written every minute; a hung bot is restarted.

## Mode and schedule

- `shadow` → everything only to the coordinator; `live` → normal. Switch with `/admin-mode`, or schedule
  `live_from: "DD/MM/YYYY HH:MM"`. The stored mode wins over `mode` in the config.
- Change times or switch features on/off in `config/config.yaml` → `schedule` (e.g. `daily_digest: "09:00"`,
  `weekly_overview: "MON 08:30"`, `team_meeting: "TUE 17:00"`) or on the panel's Schedule screen; the bot moves
  its jobs within 30 s, no restart. Reference: [docs/en/03-configuration.md](docs/en/03-configuration.md).

## Knowledge base

- Jira is reindexed every night at 02:00; now: `/admin-reindex`.
- New documents: upload them on the panel's Knowledge base screen (0.7.0+) and press "Approve new and rebuild"; the same screen
  replaces and deletes files. Without the panel: copy them to the documents folder, `/admin-reindex` (lists new and skipped files
  with reasons), then `/admin-reindex new:approve`. Shell: `docker compose exec bot python -m app.ai.assistant --lista` /
  `--indeksuj`. Without approval, new files never enter the index.
- Free the GPU for other work: `docker compose stop ollama` (the bot keeps reminding; AI commands reply that AI is
  unavailable), later `docker compose --profile ai up -d`.
- Switch AI off: `ai.enabled: false`, `docker compose restart bot`, `docker compose stop ollama`.

## People

- **New person:** invite to Jira, give the Discord team role, add an entry in `people` (Jira accountId, Discord ID),
  in the config or on the panel's People and leads screen (the bot reloads it within 30 s).
- **Person changes Jira account:** new accountId in `people`, then move their items with
  `python tools/jira_seed.py --aktualizuj --dry-run` → without `--dry-run` → `--sprawdz`.

## Plan changes

After a planning meeting: edit `data/plan_seed.json` → `tools/jira_seed.py --aktualizuj --dry-run` → apply →
`--sprawdz` (0 differences). If milestones or responsibilities changed, copy `data/plan_seed.json` to the server and
`docker compose restart bot`. Details: [docs/en/07-plan-import.md](docs/en/07-plan-import.md).

## Jira token (once a year)

The bot reminds the coordinator 30, 14 and 7 days before `jira.token_expires`.

1. admin.atlassian.com → Directory → Service accounts → the bot's account → new token with scopes `read:jira-work`,
   `write:jira-work`, `read:jira-user`, valid 365 days.
2. Replace the value after `JIRA_TOKEN=` in `.env` (save as UTF-8).
3. Put the new date in `jira.token_expires` (`DD/MM/YYYY`).
4. `docker compose up -d --force-recreate bot`; the log should show `Jira: projekt PROJ, elementów: …`.
5. Revoke the old token.

Discord token: Developer Portal → your application → Bot → Reset Token → `DISCORD_TOKEN=` in `.env` →
`docker compose up -d --force-recreate bot`.

## Backups and restore

Every day at 03:15: `data/backups/meczydupek_YYYY-MM-DD.db`, kept `backup.keep_days` (14) days. The task data itself
lives in Jira; the bot database holds only sent reminders, leave, the mode and the AI question log.

Restore:

```bash
docker compose stop bot
cp data/backups/meczydupek_YYYY-MM-DD.db data/meczydupek.db
rm -f data/meczydupek.db-wal data/meczydupek.db-shm
chown 10001:10001 data/meczydupek.db      # MDK_UID:MDK_GID
docker compose start bot
```

**A small recovery set on a second disk** (Windows server): `powershell -ExecutionPolicy Bypass -File deploy\kopia_na_dysk.ps1 -Cel D:\AssPainer_copy`
writes one ZIP with the program and the settings (under 1 MB) and a note on how to use it, in Polish. It never contains `.env`, the bot database, the documents
or the AI models. With `-Codziennie` (administrator PowerShell) it runs every day at 04:00 and writes only when something has changed; `-Usun` turns that off.
When you rebuild the bot without a copy of the database, set `mode: live` in `config/config.yaml` before the first start. Otherwise the bot takes it for its first
run and sends everyone the one-off start list again.

## Admin panel

Optional web panel (version 0.4.0+; 0.5.0 adds the Tasks screen and light/dark themes, 0.6.0 the choice of the bot's icon, 0.7.0 uploading documents and rejecting proposals), same image as the bot, listening on `127.0.0.1:8780` only. What it does:
[docs/en/11-admin-panel.md](docs/en/11-admin-panel.md).

| What | How |
|---|---|
| first time | the `config/` folder must be writable for `MDK_UID` (the panel saves `config.yaml`; the bot keeps reading it read-only), and so must the documents folder if you want to upload files through the panel |
| create an account | `docker compose --profile panel run --rm panel python -m app.panel.konto dodaj admin` (password typed twice, at least 12 characters) |
| other account commands | `… konto haslo LOGIN` (new password), `usun LOGIN`, `lista`, `odblokuj LOGIN` (lift a lockout after 5 failed sign-ins) |
| start / stop | `docker compose --profile panel up -d panel` / `docker compose --profile panel stop panel` |
| open | `http://localhost:8780` on the server; remotely `ssh -L 8780:127.0.0.1:8780 <server>`, then `http://localhost:8780`; on a Windows + WSL2 server in a ZeroTier network also `http://<server-zerotier-address>:8780`, see below |
| Windows desktop shortcut | `START_BOT--en.bat` creates it when the panel is running and there is none yet (off: `set "SHORTCUT="` at the top of the file). By hand, no administrator needed: `powershell -ExecutionPolicy Bypass -File deploy\skrot_panelu.ps1`; it finds the port in the Compose files and checks that the panel answers. On another computer add `-Adres http://<server>:8780`, or without the bot's files: right-click the desktop → New → Shortcut and paste the address |
| logs | `docker compose --profile panel logs --since 24h panel` |

- The panel never sees the tokens: its container gets no `.env`. Everything it changes is in History and log, with
  a one-click restore of any earlier `config.yaml`.
- Buttons that need the bot (read Jira, preview, rebuild the knowledge base, switch mode, check people, test Jira, change the Discord avatar and,
  since 0.5.0, the actions on the Tasks screen: accept, reject a proposal (0.7.0), done, in progress, block, unblock, mark as obsolete (0.8.0), ask to reschedule) are queued
  in the bot's database; the bot handles them within a few seconds. If the bot is down, the panel says so and the requests
  wait.
- Files on the Knowledge base screen are written to and deleted from the documents folder directly, there is no trash. To let the panel only read it, add
  `- ./dokumenty:/docs:ro` to the `volumes` of the `panel` service in `docker-compose.override.yml`.
- Panel data: `data/panel.db` (accounts, sessions, log, config history). The daily backup covers only the bot
  database; if `panel.db` is lost, create the account again (the config itself is untouched).
- Windows + WSL2 server with ZeroTier: `deploy/panel_zerotier.ps1 -Adres <server-zerotier-address> -Komputery <address>[,<address>]` (administrator PowerShell)
  opens the panel on the server's ZeroTier address for the listed computers only. The panel itself still listens on 127.0.0.1; `-Usun` undoes everything.
- Behind a TLS reverse proxy set `MDK_PANEL_SECURE_COOKIE=1` and add the host name to `MDK_PANEL_HOSTS`.

## Updating the code

1. Build a package: `python scripts/paczka.py` (on the admin's computer).
2. On the server: back up `config/config.yaml`, unpack the package over the bot folder, compare the config.
3. `docker compose build bot`, `docker compose --profile ai up -d`, after a minute `docker compose logs --since 5m bot`. If you
   use the panel: `docker compose --profile panel up -d panel` as well, otherwise it stays on the old image.
4. `/admin-status` – the first line shows the new version.

Rollback: previous image tag in `docker-compose.yml` (e.g. `meczydupek-bot:0.5.0`), then `docker compose up -d bot`. An older version does not start with keys it does not know (`icon` since 0.6.0, `language` and `schedule.holidays_country` since 0.3.0), so restore the config backup from step 2 first.

## Troubleshooting

| Symptom | What to do |
|---|---|
| Bot silent, `/admin-status` does not answer | `docker compose --profile ai ps`; on WSL2 check that the distribution runs (START file) |
| Bot did not come back after a reboot | Task Scheduler → the autostart task (enabled? last result); start manually |
| Does not start: "brak JIRA_TOKEN/DISCORD_TOKEN" (missing token) | fill `.env`, `docker compose up -d --force-recreate bot` |
| "Jira odrzuca token" (Jira rejects the token) | new token (above); the bot keeps working on the last state it read |
| Commands not visible in Discord | check `discord.guild_id`; invite with scope `applications.commands`; `docker compose restart bot` |
| "This bot works only for team PROJ." | the person needs the team role or an entry in `people` |
| Someone gets no DMs | they block DMs from server members; the bot mentions them on the channel and tells the coordinator |
| `unhealthy` | `docker compose logs bot`; the bot restarts itself after 10 minutes hung |
| AI suddenly takes minutes instead of seconds | the container lost the GPU after a system update (`systemctl daemon-reload`) and the model runs on the CPU. Check: `docker exec meczydupek-ollama nvidia-smi`; fix: `docker restart meczydupek-ollama`. To prevent it, list the GPU device explicitly, as in `deploy/docker-compose.override.wsl.yml` |
| "AI is temporarily unavailable" | is `meczydupek-ollama` running (`docker compose --profile ai ps`, `docker compose logs ollama`)? is the GPU busy? |
| Panel: "Nie mogę zapisać config.yaml" (cannot save) | make `config/` writable for `MDK_UID`; the file stays unchanged until then |
| Panel: "bot is not responding" banner | the bot has not written its status for over 3 minutes – check the bot as above |
| `CERTIFICATE_VERIFY_FAILED` | your network inspects HTTPS – see [deployment](docs/en/09-deployment.md#networks-that-inspect-https) |

## Never

- Run a second copy of the bot with the same Discord token.
- Put tokens in `config.yaml`, logs, issues or chat.
- On WSL2: `wsl --shutdown` or `wsl --unregister meczydupek`.
