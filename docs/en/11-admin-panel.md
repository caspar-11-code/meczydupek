# 11. Admin panel

[Documentation index](../README.md) · Polish counterpart: [10 Panel administratora](../pl/10_PANEL_ADMINISTRATORA.md)

**Status:** available since version 0.4.0; version 0.5.0 adds the new look, light and dark themes and the Tasks screen, 0.6.0 the choice of the bot's icon, 0.7.0 uploading documents and rejecting proposals, 0.8.0 marking tasks as obsolete, 0.8.1 the full text of a request's result in a pop-up on the Overview screen. The panel is optional: the bot works the same without it, and
`config/config.yaml` and the `/admin-*` commands on Discord keep working. Day-to-day commands: [RUNBOOK](../../RUNBOOK.md#admin-panel).

## What it is for

A small web panel on the bot's server where the administrator can see the bot's state and change its settings
without editing YAML and without Discord: schedules and reminder rules, people and area leads, mode, the knowledge
base and the AI. Since 0.5.0 it also shows the tasks from Jira, accepts proposals from `/add` (since 0.7.0 it can also
reject them) and offers quick task actions (through the bot, like the Discord commands). The interface is in English and Polish (switch at the top of
each page).

## Principles

1. **Jira stays the source of truth for the plan.** The panel configures the bot. Changes to tasks (accept, done,
   in progress, blocked, obsolete, reschedule request) are made by the bot with the same functions as the Discord commands;
   rejecting a proposal (since 0.7.0) exists only in the panel – the bot closes it as Done with the label `odrzucone`.
   The panel never deletes anything and never changes titles, descriptions or the plan.
2. **Nothing is exposed to the internet.** The panel listens on `127.0.0.1:8780` only. Remote access goes through an
   SSH tunnel.
3. **One validation.** The panel validates with the same pydantic `Config` model the bot uses
   (`app.config.parse_config`), so it can never save a config the bot would reject.
4. **Every change is reversible and logged.** Atomic writes, a history of config versions with restore, an audit log
   of who changed what, when and from which address.
5. **Secrets never travel to the browser.** The panel does not read `.env` (its container gets no tokens). Tokens are
   shown only as "set / not set" (from the bot's status record) and the expiry date from the config.
6. **Same content rules as the bot.** No fields for hours, estimates, money or contracts; text with blocked words is
   not saved.
7. **Self-contained.** Server-rendered pages, no CDN, no external fonts or scripts, a strict CSP.

## Screens

The menu has three groups: **Bot** (Overview, Tasks, Preview, Mode), **Settings** (Schedule, Reminders, People and
leads, AI, Knowledge base, Appearance) and **System** (Jira connection, History and log).

| # | Screen | What it shows | What it changes |
|---|---|---|---|
| 1 | **Overview** | a dashboard: tiles with an OK / attention / error state – bot (alive or not, last signal, version), mode, last Jira read, token, tasks (open, overdue, blocked, waiting for acceptance), AI; a timeline of the next messages ("in 5 days"), recent errors and requests (since 0.8.1 a shortened result opens in full in a pop-up: hover, click or Enter) | buttons "Read Jira now", "Rebuild knowledge base" |
| 2 | **Tasks** (since 0.5.0) | tasks, sub-tasks and decisions from the bot's last Jira read; filters: status, person, area (ID prefix), kind, search, and quick ones: overdue, blocked, waiting for acceptance, reschedule requests; the "Waiting for acceptance" queue (proposals from `/add`, each with "proposed by: …" – the name from the bot's note in the description, matched by Discord account ID); a task card: owner, support, lead, window, parent, dependencies, labels, description, link to Jira | accept (person + window; the window is optional when there is a due date – like `/accept`), reject a proposal (since 0.7.0: a separate confirmation page with an optional reason; the bot closes the task as Done with the label `odrzucone`, deletes nothing, and the person who proposed it gets a message if they are in the config), Done (since 0.8.0 also for a proposal somebody has already done), In progress, Block, Unblock, Ask to reschedule (month + reason; the due date in Jira stays – like `/reschedule`), Mark as obsolete (since 0.8.0: the reason is required, works on a task that is already Done too – like `/obsolete`; obsolete tasks have their own status in the filter and a "Go back to this task" button); each action after a confirmation, through the bot's request queue |
| 3 | **Schedule** | sending window, team meeting and brief, weekly summary, daily digest, weekly overview, plan changes report, holiday country (code such as PL, DE – the same days off as the bot); under each the next run ("Tue 29/12/2026 16:00") | `schedule.*` (including `holidays_country`) |
| 4 | **Reminders** | days before start and due date, escalation thresholds, decision and token reminders, coordinator messages, overdue details on the channel | `reminders.*`, `coordinator_messages.*`, `public_overdue_details` |
| 5 | **People and leads** | people with Jira account and Discord ID, a "Check in Jira and Discord" button (result: found / missing / not set), the coordinator, area → lead | `people`, `leaders` (exactly one coordinator; a lead must be a listed person or the coordinator) |
| 6 | **Preview** | what the bot will send in the next 1–31 days, day by day, with a recipient filter (same as `/admin-preview`) | – |
| 7 | **Knowledge base** | the files in the documents folder, each with its state: in the index (how many fragments), new, new version, no text, unreadable or skipped, with the reason; index size, last rebuild and whether it worked | since 0.7.0 the files: upload (drag and drop too), replace with a new version, delete, each after a confirmation; rebuild, rebuild and approve new files (same as `/admin-reindex`) |
| 8 | **AI** | enabled, models available in Ollama and the model in memory (from its API), `keep_alive`, daily limit, question retention, excluded file patterns | `ai.*` |
| 9 | **Appearance** (since 0.6.0) | four bot icons to choose from (clock, bell, calendar, woodpecker) with a preview of a Discord message and a browser tab; the picture as a 512 px PNG to download | `icon` – the logo and favicon of the whole panel, at once; if you want, the bot also sets the same icon as its avatar on Discord |
| 10 | **Mode** | current mode and where it comes from (database or config), scheduled `live_from`, bot language | switch `shadow`/`live` (password required), schedule or cancel a switch, "Bot language" (`language`: Polish or English – commands, messages and AI answers; takes effect after a bot restart) |
| 11 | **Jira connection** | site, project, token "set" and expiry date; the connection test shows the bot account and the detected types, statuses, fields and link types | `jira.poll_minutes`, `board_id`, `token_expires`, custom names |
| 12 | **History and log** | config versions with diffs, sign-ins and actions in the panel | restore a version (password required) |

The panel has its own interface language (switch at the top), independent of the bot language; command names in the
panel's descriptions (`/admin-preview` or `/mdk-podglad`) follow the bot language from the config. Messages in Preview
and request results are in the bot language. `schedule.holidays_country` and `icon` apply without a restart.

## Look and feel

- The look of the product page: the same colours, an SVG logo and favicon (since 0.6.0 you choose the icon); the name is "AssPainer" in the English panel
  and "Męczydupek" in the Polish one. System fonts, nothing loaded from outside.
- **Light and dark themes** – the system setting by default, a switch in the top bar, the choice remembered in the
  browser (no flash on load: `static/theme.js` runs in the page head).
- **Sign-in:** a split screen (logo and a few words about the bot on the left; on a phone only the form), "show
  password", a Caps Lock warning, clear messages: wrong credentials, too many attempts (with how long to wait),
  session expired, signed out. Below the form only a dot "bot running / not responding" – no project data.
- **Saving:** a confirmation after saving, a warning when leaving with unsaved changes, live field checks, a confirm
  dialog before actions (keyboard friendly, focus on "Cancel").
- Phones (from 375 px): the menu slides in from a button, tables become rows or scroll inside their card.
- Accessibility: WCAG 2.1 AA contrast in both themes (text ≥ 4.5:1, field borders and focus ≥ 3:1 – checked by
  `tests/test_panel_contrast.py`), visible focus, keyboard support, a "Skip to content" link.

Banners at the top of every page warn when the bot has not reported its state yet, has not reported for over
3 minutes, the config file is invalid, the bot rejected the config (and keeps the previous one), or changes are
waiting for a bot restart.

## How it works

- **A separate `panel` service** in the same Compose project, behind the `panel` profile – without `--profile panel`
  it never starts. Same image as the bot (`meczydupek-bot:<version>`), command `python -m app.panel` (FastAPI +
  Jinja2 on uvicorn). Hardened like the bot: non-root, read-only root filesystem, all capabilities dropped. It mounts
  `config/`, `data/` and the documents folder read-write; for the bot, `config/` and the documents stay read-only. No Docker socket, no `.env`.
- **Config reload in the bot:** every 30 s the bot checks whether `config.yaml` changed. A valid file is applied at
  once and the schedule jobs are moved without a restart. An invalid file is ignored – the bot keeps the previous
  version and records the error in its status record, which the panel shows. A few keys take effect only after a bot
  restart: `timezone`, `jira.site`, `jira.cloud_id`, `jira.api_base`, `jira.project_key`, `jira.custom_names`,
  `jira.ids`, `discord.guild_id`, `ai.enabled`, `ai.ollama_url`, `ai.embed_model`, `ai.docs_path`, `language` (slash command names are registered at start) – the panel warns
  about them.
- **Panel requests to the bot** go through the `panel_requests` table in the bot's SQLite database
  (`data/meczydupek.db`): read Jira, preview, rebuild the index (with or without approving the files listed in the question), forget deleted
  files, switch mode,
  check people, test Jira, change the Discord avatar. The bot polls the queue every 5 s, runs each request with the same code as the `/admin-*`
  commands and stores the result; the panel shows it when the page refreshes. Requests interrupted by a bot restart are
  marked as failed. No new network channel.
- **Knowledge base files** (since 0.7.0): the panel saves them straight to the documents folder and never opens them itself. A new file waits
  for "Approve new and rebuild" and only then does the bot use it; a new version of a known file needs no approval, only a rebuild (the
  button or 02:00). After a deletion the panel sends a `forget` request: the bot drops the file's fragments from the index at once, even
  with the AI off. There is no trash and no download.
- **Task actions** (request kind `task`, since 0.5.0): the panel checks the input (a team member – never the
  coordinator, a window MM/YYYY–MM/YYYY, a month, a reason without blocked words), the bot checks it again and runs the
  action with the command functions (`/accept`, `/done`, `/in-progress`, `/blocked`, `/unblock`, `/obsolete`, `/reschedule`) on
  behalf of the coordinator. The Jira comment says "via the admin panel: LOGIN" instead of "via Discord", and
  notifications say "coordination". Notifications (lead, assignee, for a proposal also the person who made it) go out as with the commands. Rejecting (`reject`,
  since 0.7.0, no Discord command): first a confirmation page (`/zadania/<key>/odrzuc`; the server only accepts
  `confirmed=1`), then the bot reads the task from Jira again, sets Done, removes `do-akceptacji`, adds `odrzucone`,
  adds a comment with the optional reason and messages the person who proposed it – only someone in the config with a
  Discord ID, never the coordinator or a guest. The panel and the bot read the proposer from the bot's note "Added … via
  Discord: …" in the description. The bot leaves rejected tasks, sub-tasks and decisions out of its data (overview,
  reminders, briefs, summaries, AI index); the change report says "Rejected". To bring a proposal back: in Jira, remove `odrzucone`, add `do-akceptacji` and move the task to To Do. After an action the
  bot refreshes the task, so the panel shows the change at once; everything else comes from the Jira read every
  `jira.poll_minutes`.
- **Discord avatar** (request kind `avatar`, since 0.6.0): the panel sends only the name of the icon and the bot takes
  the picture from its own files (`app/panel/static/awatar-*.png`), so no other picture can be uploaded through the
  panel. Discord limits how often an avatar can change; when it refuses, the panel shows the reason.
- **Status record** of the bot (`panel_status` in the same database, every 30 s): version, mode, last Jira read, item
  count, tokens set/not set, AI, config error, keys waiting for a restart.
- **Panel database** `data/panel.db`: admin accounts (argon2 hashes), sessions, sign-in attempts, the audit log and the
  config version history. Before the first change the panel saves the file as it found it, so you can always go back.
- **Writing the config:** comments in the file are kept, but the panel normalises the formatting (alignment,
  single-line lists, quoted strings). If someone edited the file by hand in the meantime, the panel does not overwrite
  those changes – it reports a conflict.

## Security

| Topic | Implementation |
|---|---|
| Network | `127.0.0.1:8780` only; on a WSL2 server it is reachable from the Windows browser at `http://localhost:8780`. Remotely: `ssh -L 8780:127.0.0.1:8780 <server>`, then `http://localhost:8780`, or on a Windows + WSL2 server its ZeroTier address, open only to the computers you list (`deploy/panel_zerotier.ps1`). The `Host` header is checked (DNS rebinding protection); extra names: `MDK_PANEL_HOSTS`. |
| Accounts | administrators only. Accounts are created with a command on the server, never through the web page; passwords have at least 12 characters. |
| Sign-in | lockout after 5 failed attempts in 15 minutes (per login and per address), lifted with the `odblokuj` command; sign-out after 30 minutes idle (`MDK_PANEL_IDLE_MINUTES`) and after 12 hours at most. |
| Sessions | server-side, cookie `HttpOnly`, `SameSite=Strict`, `Secure` behind TLS (`MDK_PANEL_SECURE_COOKIE=1`); a CSRF token in every form; switching the mode and restoring a version ask for the password again. |
| Headers | CSP `default-src 'self'`, `frame-ancestors 'none'`, `X-Frame-Options: DENY`, `nosniff`, `no-referrer`, pages not cached. Requests over 1 MB are rejected (413), except file uploads. |
| Uploaded files | only when signed in and with a CSRF token; .docx, .xlsx, .pdf, .txt and .md, up to 25 MB per file, 20 files and 100 MB at once; the content must match the extension, the name must not contain a path or control characters; saved through a temporary file, so the bot never sees half a file. The bot reads each file in a separate process (`app/ai/reader.py`) with limits on time, memory and text length, without the tokens. Every upload and deletion is in the log. |
| Secrets | the panel never reads them; tokens stay in the bot's `.env`. Rotating a token is still done by hand ([RUNBOOK](../../RUNBOOK.md#jira-token-once-a-year)). |
| Audit | sign-ins (successful and failed), every change with its config diff, requests to the bot, restores. |
| Failure | panel down → the bot keeps working; bot down → the panel shows the last known state and queues requests. |
| Demo mode | only in a demo environment with fictional data: `MDK_PANEL_DEMO=1` together with `MDK_PANEL_DEMO_LOGIN` and `MDK_PANEL_DEMO_PASSWORD` shows the test account on the sign-in screen and a DEMO badge in the panel. Never set these on a real server; production has no default account or password (accounts come from `konto dodaj`). Without the flag the hint never shows, even when the login and password are set (tested). |

## Getting started

1. The `config/` directory must be writable for the container user (`MDK_UID`), and so must the documents folder if you want to upload files
   through the panel.
2. Create an account: `docker compose --profile panel run --rm panel python -m app.panel.konto dodaj admin`
   (password typed twice). Other subcommands: `haslo LOGIN` (change password), `usun LOGIN` (remove), `lista`
   (list), `odblokuj LOGIN` (lift a lockout).
3. Start: `docker compose --profile panel up -d panel`; stop: `docker compose --profile panel stop panel`.
4. Open `http://localhost:8780` (remotely through the SSH tunnel).
5. A shortcut on the Windows desktop: `START_BOT--en.bat` creates it when the panel is running, or do it by hand with
   `powershell -ExecutionPolicy Bypass -File deploy\skrot_panelu.ps1` (it finds the port itself; on another computer add
   `-Adres http://<server>:8780`).

## Scope

**In scope (done):** the twelve screens above; English and Polish; tests without Jira or Discord
(`tests/test_bridge.py`, `tests/test_panel_auth.py`, `tests/test_panel_forms.py`, `tests/test_panel_tasks.py`,
`tests/test_panel_docs.py`, `tests/test_panel_look.py`, `tests/test_panel_server.py`, `tests/test_panel_contrast.py`).

**Out of scope:** deleting anything in Jira, editing titles, descriptions and the plan (that stays in Jira and
`tools/jira_seed.py`), assigning tasks to the coordinator, managing Jira or
Discord accounts, several teams in one panel, anything about hours, estimates, money or contracts, exposing the panel
directly to the internet.

**Possible later additions:** sign-in with Discord, a reverse proxy guide with TLS and company sign-in, write-only token rotation, read-only access
for area leads.
