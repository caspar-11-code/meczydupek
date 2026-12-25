# 3. Configuration reference

[Documentation index](../README.md) · Polish counterpart: comments in [config.example.yaml](../../config/config.example.yaml)

AssPainer reads two files:

| File | Contents | Where |
|---|---|---|
| `config/config.yaml` | everything except secrets; validated with pydantic at start-up (unknown keys are an error) | `MECZYDUPEK_CONFIG` or `config/config.yaml` |
| `.env` | `JIRA_TOKEN`, `DISCORD_TOKEN` | `MECZYDUPEK_ENV`, then `~/.meczydupek/.env`, then `.env` in the project; in Docker: `.env` next to `docker-compose.yml` |

Values `""` or containing `……` (the placeholder in the sample file) count as "not set". Dates are `DD/MM/YYYY`, times
`HH:MM` (24 h), weekly times `MON 08:30` (`MON TUE WED THU FRI SAT SUN`). After a change the bot reloads
`config.yaml` by itself within 30 s (an invalid file is ignored and the previous one stays in use); only `timezone`,
`jira.site`, `jira.cloud_id`, `jira.api_base`, `jira.project_key`, `jira.custom_names`, `jira.ids`,
`discord.guild_id`, `ai.enabled`, `ai.ollama_url`, `ai.embed_model`, `ai.docs_path` and `language` (slash command
names are registered at start) need `docker compose restart bot` (after a change in `.env`: `docker compose up -d --force-recreate bot`). Most of these
settings can also be changed in the [admin panel](11-admin-panel.md).

## Top level

| Key | Default | Meaning |
|---|---|---|
| `language` | `pl` | `en` or `pl`: the language of the whole bot – command and option names, replies, messages, AI answers ([below](#language)). |
| `icon` | `clock` | The bot's icon in the admin panel: `clock`, `bell`, `calendar` or `woodpecker` (screen Appearance, which can also set it as the Discord avatar). Applies without a restart. |
| `timezone` | `Europe/Warsaw` | Time zone for all schedules. |
| `mode` | `shadow` | `shadow` (everything only to the coordinator) or `live`. A mode set with `/admin-mode` or `live_from` is stored in the database and wins. |
| `live_from` | – | `"DD/MM/YYYY HH:MM"`: one-time scheduled switch to `live` (within working hours of a working day), same as `/admin-mode live`. |
| `variant` | `podstawowy` | `podstawowy` (base plan) or `przedluzenie` (plan with an extension stage): which plan stages count. |
| `public_overdue_details` | `false` | `false`: the channel gets only counts of overdue items; details go privately. |

## `jira`

| Key | Default | Meaning |
|---|---|---|
| `site` | – (required) | `https://<site>.atlassian.net` – used for links. |
| `cloud_id` | – (required) | From `https://<site>.atlassian.net/_edge/tenant_info`. |
| `api_base` | `https://api.atlassian.com/ex/jira/{cloud_id}` | API base for service account tokens. |
| `project_key` | `PROJ` | Jira project key. |
| `service_account_id` | – | accountId of the bot's service account (so the bot can tell its own changes). |
| `token_expires` | – | `DD/MM/YYYY`; reminders before expiry (see `reminders.token_expiry_days`). |
| `poll_minutes` | `10` | How often the bot reads Jira (1–1440). Commands update the state immediately anyway. |
| `custom_names` | see below | Names of your custom types, status and field. |
| `ids` | `{}` | Optional fixed IDs: `types` (epic, task, subtask, decision, idea), `statuses` (ideas, todo, in_progress, blocked, done), `fields` (start, support). Empty = discovered automatically. |
| `board_id` | – | Board number from `/boards/<n>`, for links in `/plan`. |

`custom_names` defaults: `decision_type: Decyzja`, `idea_type: Pomysł`, `ideas_status: Pomysły`,
`blocked_status: Zablokowane`, `support_field: Wsparcie`.

## `discord`

| Key | Default | Meaning |
|---|---|---|
| `guild_id` | – | Your Discord server ID. Commands are registered on this server only (they appear at once). |
| `channel_id` | – | The bot's channel for briefs and summaries. |
| `team_role` | `zespol` | Members with this role, and people listed in `people`, can use the commands. |

## `people`

One entry per person, keyed by the name the bot uses in messages:

```yaml
people:
  Damian: {role: koordynacja, assign_tasks: false, jira_account_id: "…", discord_id: 123…}
  Bartek: {jira_account_id: "…", discord_id: 456…}
```

| Key | Default | Meaning |
|---|---|---|
| `role` | – | `koordynacja` for exactly one person: the coordinator (bot admin). |
| `assign_tasks` | `true` | `false`: never treated as responsible for tasks. |
| `jira_account_id` | – | Jira accountId (from the user's profile URL or the API). |
| `discord_id` | – | Discord user ID (Developer Mode → Copy ID). |

## `leaders`

Area prefix → person (or `koordynacja`): `{R1: Bartek, R2: Tomek, ORG: Bartek, PR: koordynacja, DEC: koordynacja}`.
Used for escalation and for news about blocked items, date requests and new tasks in the area. When the lead is the
coordinator, or the lead is responsible themselves, the matter goes only to the coordinator's reports.

## `schedule`

| Key | Default in code | Our setup | Meaning |
|---|---|---|---|
| `working_hours` | `08:00-18:00` | same | Messages are sent only within these hours, on working days. |
| `weekly_overview` | `MON 08:30` | `""` (off) | Week overview on the channel. |
| `daily_digest` | `09:00` | `""` (off) | One private digest per person per day (and escalation). Off = people use `/my-tasks`. |
| `weekly_summary` | `FRI 14:00` | same | Weekly summary on the channel and full report for the coordinator. |
| `plan_changes_report` | `08:00` | same | Plan changes report for the coordinator (only when something changed). |
| `team_meeting` | – | `TUE 17:00` | Weekly team meeting; enables the brief. |
| `meeting_brief_before` | `60` | same | Minutes before the meeting to post the brief (0–600; never earlier than the start of working hours). |
| `holidays_country` | `PL` | same | Country of the public holidays that count as days off (any code the `holidays` library knows, e.g. `GB`, `DE`, `US`). |

## `reminders`

| Key | Default | Meaning |
|---|---|---|
| `task_before_due_days` | `[7]` | Calendar days before the due date. |
| `task_before_due_workdays` | `[2, 0]` | Working days before the due date (`0` = on the day). |
| `task_before_start_workdays` | `[1]` | Working days before the start date. |
| `overdue_leader_after_workdays` | `3` | After this many working days overdue, the area lead is told once. |
| `overdue_coordinator_after_workdays` | `7` | After this many, the coordinator is told (if `coordinator_messages.reminders`). |
| `decision_before_days` | `[7]` | Calendar days before a decision's due date. |
| `decision_before_workdays` | `[1]` | Working days before a decision's due date. |
| `token_expiry_days` | `[30, 14, 7]` | Days before `jira.token_expires` to remind the coordinator. |

A reminder that falls on a day off moves to the previous working day; an "after due" one moves to the next working
day. Task and decision reminders are part of the daily digest, so they need `schedule.daily_digest`.

## `coordinator_messages`

| Key | Default | Meaning |
|---|---|---|
| `reminders` | `false` | Task and decision reminders, escalations and news about blocks and requests for the coordinator. |
| `team_reports` | `true` | Friday report and plan changes report. |

Technical messages (start, Jira errors, token expiry) always go to the coordinator.

## `exports`

| Key | Default | Meaning |
|---|---|---|
| `weekly_xlsx` | `true` | Every Friday `data/exports/plan_YYYY-MM-DD.xlsx`: ID, key, title, epic, responsible, support, start, due, status; decisions on a second sheet. |
| `path` | `data/exports` | Where to write. |

## `ai`

| Key | Default | Meaning |
|---|---|---|
| `enabled` | `false` | Master switch for all AI. Reminders work either way. |
| `ollama_url` | `http://ollama:11434` | Ollama address (inside the Compose network by default). |
| `llm_model` | `SpeakLeash/bielik-11b-v3.1-instruct:Q8_0` | Chat model. Smaller quantizations (`Q6_K`, `Q4_K_M`) need less GPU memory. |
| `embed_model` | `bge-m3` | Embedding model for retrieval (multilingual). |
| `gpu_device` | – | GPU number (from `nvidia-smi`); in Compose set `OLLAMA_GPU` in `.env`. |
| `docs_path` | `/docs` | Documents folder inside the container (from `MDK_DOCS`, default `./dokumenty`; the bot only reads it, the admin panel can add and delete files). |
| `keep_alive` | `20m` | How long the model stays in GPU memory after the last question. |
| `questions_per_user_per_day` | `20` | Daily limit per person. |
| `keep_questions_days` | `30` | How long question texts are kept in the log. |
| `exclude_name_patterns` | English finance/contract words (`language: pl`: Polish and English) | Files whose names contain any of these (case and Polish letters ignored) are never indexed; a new pattern works at once. |

## Language

`language: en` makes the whole bot English: slash commands get English names (`/my-tasks`, `/done`, `/blocked`,
`/reschedule`, `/ask`, `/admin-status` …, full list in [4. Commands](04-commands.md)), option names and choices are
English (`range:week`), and so are replies, reminders, briefs, summaries, the XLSX headers and the AI instructions.
`language: pl` (the default) is the Polish original. One language per installation; after a change restart the bot –
Discord shows the new command names within a minute.

With `language: en`:

- the coordinator may be written as `role: coordinator` in `people` and as `coordinator` in `leaders`;
- the defaults of `jira.custom_names` are English (`Decision`, `Idea`, `Ideas`, `Blocked`, `Support`) – set them to
  the names your Jira really uses;
- pick an AI model that is strong in English (`ai.llm_model`).

Plan IDs, Jira labels used by the bot (`do-akceptacji`, `zespol`, …) and log messages stay the same in both languages.

## `backup`

| Key | Default | Meaning |
|---|---|---|
| `keep_days` | `14` | Daily SQLite backups at 03:15 in `data/backups/`, kept this many days. |

## Environment variables (Compose)

| Variable | Default | Meaning |
|---|---|---|
| `JIRA_TOKEN`, `DISCORD_TOKEN` | – | Secrets (required). |
| `MDK_UID`, `MDK_GID` | `10001` | User the bot container runs as. |
| `MDK_DOCS` | `./dokumenty` | Host folder with documents for the AI (read-only for the bot, writable for the admin panel). |
| `OLLAMA_GPU` | `0` | GPU for the Ollama container. |
| `SSL_CERT_FILE` | – | CA bundle when your network inspects HTTPS (see [deployment](09-deployment.md#networks-that-inspect-https)). |
| `MECZYDUPEK_CONFIG`, `MECZYDUPEK_DATA`, `MECZYDUPEK_ENV` | – | Override paths of the config, the data folder and `.env` (outside Docker). |

## Examples

**Quiet team (our setup):** no daily messages, a brief before the Tuesday meeting, a Friday summary.

```yaml
schedule:
  working_hours: "08:00-18:00"
  weekly_overview: ""
  daily_digest: ""
  weekly_summary: "FRI 14:00"
  plan_changes_report: "08:00"
  team_meeting: "TUE 17:00"
  meeting_brief_before: 60
```

**Close follow-up:** daily digest with escalation, a Monday overview, reminders 14 and 7 days before the due date.

```yaml
schedule:
  weekly_overview: "MON 08:30"
  daily_digest: "09:00"
  team_meeting: "THU 10:00"
  meeting_brief_before: 30
reminders:
  task_before_due_days: [14, 7]
  task_before_due_workdays: [2, 0]
  overdue_leader_after_workdays: 2
```

**AI on a smaller GPU:**

```yaml
ai:
  enabled: true
  llm_model: "SpeakLeash/bielik-11b-v3.1-instruct:Q4_K_M"
  keep_alive: "10m"
```
