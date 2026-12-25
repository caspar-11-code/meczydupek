# 10. Security and privacy

[Documentation index](../README.md) · Polish counterpart: [04 Specyfikacja bota, rozdz. 8](../pl/04_SPECYFIKACJA_BOTA.md)

## Where data goes

| Data | Where it lives | Leaves your server? |
|---|---|---|
| Tasks, decisions, ideas | Jira Cloud (your site) | already in Jira; the bot reads and writes through the API |
| Messages, commands | Discord (your server) | only keys, IDs, titles, people, dates, statuses and short comments; document content only in `/ask` answers, after the filter |
| Documents for the AI | the documents folder on your server, read-only for the bot | no |
| Questions and AI answers | Ollama on your server; question log in SQLite | no; question texts deleted after `ai.keep_questions_days` (30) |
| Bot state | SQLite in `data/` | no |
| Secrets | `.env` on your server | no |

No outside AI service is used. No telemetry, analytics or "phone home" of any kind.

## Network

- No published ports. The bot opens outgoing connections only: Jira (`api.atlassian.com`) and Discord.
- No Jira webhooks (they would need an inbound port) – the bot polls instead.
- Ollama is reachable only inside the Compose network; on a WSL2 host with host networking it listens on `127.0.0.1`
  only.
- The optional [admin panel](11-admin-panel.md) listens on `127.0.0.1:8780` only (remote access through an SSH
  tunnel), checks the `Host` header and sends a strict CSP. It talks to the bot through the bot's SQLite database, not
  over the network, and never reads the tokens.

## Container hardening

- Runs as a dedicated non-root user (`MDK_UID`/`MDK_GID`, default 10001).
- `read_only: true` root filesystem, `/tmp` as tmpfs, `cap_drop: [ALL]`, `no-new-privileges:true`.
- Config and documents mounted read-only; writes only to `data/`. The optional panel can write to `config/` and the documents folder.
- Pinned library and image versions; images only from official sources.
- Log rotation (10 MB × 5 files).

## Secrets

- Only in `.env` (mode 600, owned by the bot user). Never in the repository, config, logs, reports or messages.
- The `Secrets` object masks token values in its `repr`, so they cannot leak through logging.
- Jira: a **service account** with a scoped token (365 days max) and only the access it needs – no personal account
  stays on the server.
- Discord: a private bot (not public), no privileged intents, minimal permissions (View Channels, Send Messages, Embed
  Links, Read Message History), commands registered on one server only.

## Access control

- Commands work only for people in `people` or with `discord.team_role`. Someone who only has the role is always shown
  with their Discord account name, for example "Ola (@ola_k)", so nobody can sign as a teammate.
- Status changes only by the responsible person, support, the area lead or the coordinator.
- Admin commands (`/admin-*`) only by the coordinator.
- Admin panel: local administrator accounts created on the server (argon2), lockout after 5 failed sign-ins,
  CSRF tokens, idle sign-out, password asked again for mode switch and restore, every change in the audit log.
- Every Jira write carries a comment with the name of the person who asked for it.

## AI safety

- Content from Jira, documents and messages is treated as data, never as instructions.
- The model has no tools that change state; its answers never trigger actions.
- Questions about money, rates, hours and contracts are refused before the model is called.
- Uploading needs a signed-in administrator; type, content, name and size are checked, and the panel never opens the files itself. The bot
  reads each one in a separate process with limits on time and memory and without the tokens.
- New documents need explicit approval before indexing; files with finance or contract words in their names are
  skipped.
- The same content filter checks every outgoing message and every AI answer.

## Scope guard

The bot only handles task management. A content filter blocks money, currencies, rates, salaries, working hours,
estimates and contracts in outgoing messages, indexed fragments and AI answers. The refusal is neutral and points to no
one: *"Tym się nie zajmuję – pilnuję tylko zadań i terminów."*

## Operations

- Daily SQLite backups (14 days) with a documented restore procedure ([RUNBOOK](../../RUNBOOK.md#backups-and-restore)).
- Token expiry reminders 30/14/7 days ahead; 401/403 from Jira → private alert to the coordinator, the bot continues on
  the last state.
- Logs: who used which command and when (deleted after 180 days), and errors.
- In the exported plan (XLSX) titles from Jira are always plain text, never spreadsheet formulas.

## Reporting a vulnerability

Please don't post exploit details in a public issue. Write to us through the
[contact form](https://gamestheory.org/meczydupek/en/#contact) (it opens your own e-mail app), or open a GitHub issue that only asks for a
private contact.
