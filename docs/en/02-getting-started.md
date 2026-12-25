# 2. Getting started

[Documentation index](../README.md) · Polish counterparts: [06 Discord](../pl/06_DISCORD.md), [02 Jira](../pl/02_JIRA.md),
[RUNBOOK.pl](../../RUNBOOK.pl.md)

This guide takes you from nothing to a bot that runs in `shadow` mode, then to `live`. Plan an afternoon for the first
setup; most of it is clicking through Atlassian and Discord settings.

## 0. What you need

| | Required | Notes |
|---|---|---|
| Jira Cloud site | yes | The Free plan works (up to 10 users). You need site admin rights to create the service account. |
| Discord server | yes | You need the right to add a bot (Manage Server). |
| A machine that runs 24/7 | yes | Linux with Docker Engine and Compose, or Windows with WSL2. Small: the bot alone needs well under 1 GB of RAM. |
| GPU | only for AI | An NVIDIA GPU with enough memory for the model you choose (see [AI knowledge base](08-ai-knowledge-base.md)). Ollama can also run on CPU, with slower answers. |
| Python 3.12 | only for tools | To run the plan import, the preview and the tests on your own computer. |

## 1. Jira project

1. Create a **team-managed Kanban** project (any key; the examples use `PROJ`).
2. Work types: Epic, Task, Subtask, plus two custom types: **Decyzja** (Decision) and **Pomysł** (Idea).
3. Statuses in one workflow: **Pomysły** (Ideas, category To do) → To do → In progress → **Zablokowane** (Blocked,
   category In progress) → Done.
4. Fields: start date (built in), due date (built in) and a people field **Wsparcie** (Support, multiple users) on Task
   and Decision.
5. Turn off estimation; do not use time tracking.

Custom names can be different – set them in `jira.custom_names` ([configuration](03-configuration.md#jira)). Full
structure, labels and useful filters: [Jira setup](06-jira.md).

## 2. Service account and token

1. admin.atlassian.com → Directory → **Service accounts** → create one (e.g. "AssPainer"), give it access to Jira and
   to your project. Service accounts do not take a user seat.
2. Create an **API token with scopes**, valid up to 365 days: `read:jira-work`, `write:jira-work`, `read:jira-user`
   (or their granular equivalents).
3. Note the **cloudId**: open `https://<your-site>.atlassian.net/_edge/tenant_info`.
4. Note the token's expiry date – it goes to `jira.token_expires`, and the bot will remind you 30, 14 and 7 days before.

The bot calls `https://api.atlassian.com/ex/jira/{cloudId}/rest/api/3/…` with `Authorization: Bearer <token>`.

## 3. Discord bot

1. Discord Developer Portal → New Application → Bot. Copy the token straight into `.env` (next step). Turn off
   "Public Bot". There is a ready avatar for the bot in `docs/img/bot-avatar.png`; the admin panel has four to
   choose from (Appearance).
2. Privileged intents (Presence, Server Members, Message Content) stay **off** – the bot does not need them.
3. OAuth2 → URL Generator: scopes `bot` and `applications.commands`; permissions View Channels, Send Messages,
   Embed Links, Read Message History. Open the link and add the bot to your server.
4. Create a channel for the bot (e.g. `#deadlines`) and give it access.
5. Turn on Developer Mode in Discord, then "Copy ID" for the server, the channel and every team member.

## 4. Configuration

```bash
cp config/config.example.yaml config/config.yaml
cp .env.example .env
```

In `.env` (never commit it):

```dotenv
JIRA_TOKEN=...
DISCORD_TOKEN=...
```

In `config/config.yaml` fill at least:

```yaml
jira:
  site: "https://your-site.atlassian.net"
  cloud_id: "…"
  project_key: PROJ
  service_account_id: "…"     # accountId of the service account
  token_expires: "28/11/2027" # DD/MM/YYYY
  board_id: 1                  # from the board URL /boards/<n>
discord:
  guild_id: 123…
  channel_id: 456…
  team_role: zespol            # Discord role allowed to use the commands
people:
  Damian: {role: koordynacja, assign_tasks: false, jira_account_id: "…", discord_id: 789…}
  Bartek: {jira_account_id: "…", discord_id: …}
leaders: {R1: Bartek, ORG: Bartek, DEC: koordynacja}
```

Every key, with defaults: [configuration reference](03-configuration.md).

## 5. Your plan in Jira (optional, recommended)

If you start from a plan (a spreadsheet, a project proposal), describe it in `data/plan_seed.json` and let the import
tool create epics, tasks, subtasks, decisions, ideas and links:

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
python tools/jira_seed.py                 # dry run: shows what would be created
python tools/jira_seed.py --utworz        # create
python tools/jira_seed.py --sprawdz       # compare Jira with the plan: 0 differences expected
```

Details: [plan import](07-plan-import.md). You can also skip this and use an existing project – titles just need to
start with plan IDs for area leads and escalation to work (or rely on assignees only).

## 6. Start

```bash
docker compose up -d --build                    # bot only
docker compose --profile ai up -d --build       # bot + Ollama (then pull the models, see AI guide)
docker compose logs -f bot                      # expect: "Jira: projekt PROJ, elementów: …"
```

The bot registers its slash commands on your Discord server (visible at once) and sends the coordinator a start
message.

## 7. Shadow mode, preview, go live

1. `/admin-status` – version, mode, last Jira read, token validity, AI state.
2. `/admin-preview days:7` – what the bot would send in the next 7 days. On your computer you can also run
   `python scripts/preview.py --od 01/12/2026 --dni 30 --zrodlo jira` to get the same as a Markdown file.
3. Watch a few working days in `shadow` mode: everything arrives only to the coordinator, marked with the recipient.
4. `/admin-mode live` – or schedule it: `live_from: "03/12/2026 08:30"`. At the switch every person gets one private
   list of their open tasks and decisions.

## 8. Tell the team

Share the command list (`/help` in Discord, or [commands](04-commands.md)) and the rules: everyone updates their own
status, leads change dates and assignees, new tasks come in through `/add` and wait for `/accept`.

Next: [configuration reference](03-configuration.md) · [deployment and operations](09-deployment.md)
