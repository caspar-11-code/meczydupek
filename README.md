# AssPainer (Męczydupek): the deadline bot and project knowledge base for teams on Jira + Discord

[![License: PolyForm Noncommercial 1.0.0](https://img.shields.io/badge/license-PolyForm%20Noncommercial%201.0.0-8b7dff.svg)](LICENSE)
[![Tests](https://github.com/caspar-11-code/meczydupek/actions/workflows/tests.yml/badge.svg)](https://github.com/caspar-11-code/meczydupek/actions/workflows/tests.yml)
![Python 3.12](https://img.shields.io/badge/python-3.12-3776ab.svg)
![Docker Compose](https://img.shields.io/badge/deploy-Docker%20Compose-2496ed.svg)
![Local AI](https://img.shields.io/badge/AI-local%20(Ollama)-f5a524.svg)

[![AssPainer live demo: the admin panel on a computer and a phone. Click to open it.](docs/img/demo-en.jpg)](https://gamestheory.org/meczydupek/en/demo/)

<p align="center">
  <a href="https://gamestheory.org/meczydupek/en/demo/"><img src="https://img.shields.io/badge/%E2%96%B6%20LIVE%20DEMO-try%20it%20in%20your%20browser-8b7dff?style=for-the-badge&labelColor=5b48e8" alt="Live demo: try it in your browser" height="42"></a>
  <a href="https://gamestheory.org/meczydupek/en/"><img src="https://img.shields.io/badge/PRODUCT%20PAGE-gamestheory.org-f0a843?style=for-the-badge&labelColor=3a2a10" alt="Product page on gamestheory.org" height="42"></a>
</p>

<p align="center"><b>
  <a href="QUICKSTART.md">Quick start</a> · <a href="docs/README.md">Documentation</a> · <a href="RUNBOOK.md">Runbook</a> · <a href="README.pl.md">Polski</a>
</b></p>

AssPainer (Polish name: *Męczydupek*, roughly "the one who keeps nagging you") is a self-hosted Discord bot that keeps a
project team on schedule. It reads your Jira Cloud project, reminds people about what is due, posts a short brief before
the weekly team meeting and a summary every Friday, and lets the team update Jira straight from Discord with slash
commands. A local language model answers questions about the project from Jira and your own documents, and no project
data goes to an outside AI service.

This is not a toy project. We run it ourselves, every day, for our own R&D project team: around the clock on our own server,
with a Jira project that holds many times more epics, tasks and decisions than there are people on the team. We wrote it because e-mail notifications from Jira
were not enough and nobody wanted to chase people by hand.

> **Language.** The bot speaks **English or Polish** – one language per installation, set with `language: en` or
> `language: pl` in `config/config.yaml`. Command names, replies, reminders, briefs and AI answers follow the setting
> (`/done` in English, `/zrobione` in Polish). The documentation is in English and Polish.
> Names and the plan in `data/plan_seed.json` are fictional.

## Why teams use it

| Problem | What AssPainer does |
|---|---|
| Deadlines slip quietly; Jira e-mails get filtered away | Reminders on Discord before the start and the due date, counted in working days, with escalation of overdue work to the area lead |
| The weekly meeting starts with "so, where are we?" | A brief on the channel before the meeting: what is in progress, done since last time, overdue, blocked, and what needs a decision |
| Updating Jira is a chore, so it does not happen | Slash commands (`/done`, `/blocked`, `/in-progress`, `/reschedule`, `/add`) write to Jira for you, with a comment saying who did it |
| Knowledge is spread over Jira, notes and specs | `/ask` answers questions from Jira and your documents, with sources, using a model that runs on your own hardware |
| Plans live in a spreadsheet, Jira drifts away from it | A plan-to-Jira tool with dry runs and a drift check (`--sprawdz`: 0 differences = in sync) |
| Bots that spam get muted | Every schedule is configurable or off; by default people get messages only when something concerns them |

> **▶ [Open the live demo](https://gamestheory.org/meczydupek/en/demo/)** and click through the admin panel: tasks waiting for
> approval, the schedule, a preview of the next messages. Fictional team, nothing is saved.

## Features

**Deadlines and reminders**
- Reminders before a task starts and before it is due (calendar days and working days, both configurable), public
  holidays excluded (Polish by default, any country via `schedule.holidays_country`), messages only within working hours (default 08:00–18:00, Europe/Warsaw).
- Escalation of overdue work (part of the daily digest): the person first, after 3 working days also the area lead
  (found by the plan ID prefix, e.g. `R4-…` → lead of R4), after 7 the coordinator if you want that. Blocked items go to the
  lead with the reason.
- Optional daily digest (one private message per person per day, only when there is something to say) and an optional
  Monday overview. Both are off in our own setup: the team uses `/my-tasks` instead.
- Time away: `/away` pauses reminders for a person between two dates.

**Team rhythm**
- A brief on the channel before the weekly meeting (`team_meeting: "TUE 17:00"`, `meeting_brief_before: 60`).
- A weekly summary on the channel (`weekly_summary: "FRI 14:00"`) and a full private report for the coordinator.
- A daily "plan changes" report for the coordinator: changed dates, assignees, new and closed items.
- A weekly XLSX snapshot of the plan for reporting.

**Slash commands that write to Jira** (English names shown; with `language: pl` they are Polish – see
[docs/en/04-commands.md](docs/en/04-commands.md))
- Look up: `/my-tasks`, `/task` (details), `/decisions` (open decisions), `/agreed` (what was decided), `/summary`,
  `/plan` (board links).
- Change: `/in-progress`, `/done`, `/blocked`, `/unblock`, `/obsolete` (close something that no longer makes sense – it is
  not counted as done), `/reschedule` (ask for a new date – the bot does not move the date itself), `/idea` (new idea), `/add` (new task, waiting for acceptance), `/accept` (accept a new task: person
  and window), `/away` (pause reminders).
- Admin: `/admin-status`, `/admin-sync`, `/admin-preview` (preview the next days), `/admin-announce`, `/admin-mode`
  (shadow/live), `/admin-reindex` (rebuild the knowledge base and approve new documents).

**Project knowledge base (local RAG)**
- Indexes Jira (tasks, decisions with their outcomes, ideas, epics) and the documents you put in one folder
  (`.md`, `.txt`, `.docx`, `.xlsx`, `.pdf`). You upload, replace and delete the documents in the admin
  panel; new files enter the index only after an admin approves them.
- `/ask <question>` answers only from what it found and lists the sources (Jira key or file name). If nothing
  matches, it says so instead of guessing. `/suggest <task>` suggests next steps for a task.
- Runs on [Ollama](https://ollama.com) on your server. Default models: Bielik 11B v3.1 (a Polish LLM) and `bge-m3`
  (multilingual) embeddings. Any Ollama model can be configured – for an English-speaking team, pick a chat model
  that is strong in English.
- Uses the GPU only when asked: the model is loaded on the first question and released after 20 minutes without
  questions (`ai.keep_alive`). Answers stream into Discord while they are written; if the model has to load first, the bot
  says so right away. Daily question limit per person; one generation at a time.
- `ai.enabled: false` switches all AI off; reminders keep working.

**Works with Jira Cloud Free**
- The bot uses an Atlassian **service account**, which does not take a user seat, so it works on the Free plan
  (up to 10 users). It reads Jira every 10 minutes (`jira.poll_minutes`) and sees its own changes immediately.
- No webhooks and no open ports: the bot only makes outgoing connections to Jira and Discord.

**Safe by design**
- Scope guard: the bot only handles tasks and deadlines. A content filter blocks money, rates, working hours and
  contracts in messages, indexed documents and AI answers, and the bot declines such questions neutrally.
- Secrets only in `.env`; the container runs as a non-root user with a read-only filesystem and no capabilities.
- `shadow` mode sends everything only to the coordinator, so you can watch a few days before going `live`.

## How it works

```mermaid
flowchart LR
  subgraph Server["Your server (Docker Compose)"]
    Bot["AssPainer bot<br/>Python 3.12 · APScheduler · SQLite"]
    Ollama["Ollama (optional)<br/>LLM + embeddings"]
    Docs[("Documents folder<br/>read-only for the bot")]
    Bot -- "local HTTP, no public port" --> Ollama
    Docs -. "indexed after approval" .-> Bot
  end
  Jira["Jira Cloud<br/>(REST API v3, service account)"]
  Discord["Discord<br/>(slash commands, DMs, channel)"]
  Bot -- "read every 10 min · write on command" --> Jira
  Bot <-- "outgoing gateway connection" --> Discord
```

Details: [architecture and concepts](docs/en/01-overview.md).

## Quick start

> **New here?** [QUICKSTART.md](QUICKSTART.md) shows the bot in five minutes on your own computer
> without Jira or Discord, then the full set-up as a checklist. Or open the
> [live demo of the admin panel](https://gamestheory.org/meczydupek/en/demo/) – nothing to install.

You need Docker with Compose, a Jira Cloud site (Free is fine), a Discord server where you can add a bot, and – for the
AI part – an NVIDIA GPU (it also runs on CPU, more slowly).

```bash
git clone https://github.com/caspar-11-code/meczydupek.git && cd meczydupek
cp config/config.example.yaml config/config.yaml   # language (en/pl), Jira site, cloudId, Discord, people, leads
cp .env.example .env                               # JIRA_TOKEN (service account) and DISCORD_TOKEN
docker compose up -d --build                       # the bot alone
docker compose --profile ai up -d --build          # the bot with the local AI
```

The bot starts in `shadow` mode. Check it with `/admin-status` and `/admin-preview`, then switch with `/admin-mode live`.
Step-by-step guide: [docs/en/02-getting-started.md](docs/en/02-getting-started.md).

## Documentation

| | English | Polski |
|---|---|---|
| Overview and architecture | [01-overview](docs/en/01-overview.md) | [04 Specyfikacja bota](docs/pl/04_SPECYFIKACJA_BOTA.md) |
| Getting started | [02-getting-started](docs/en/02-getting-started.md) | [README.pl](README.pl.md), [06 Discord](docs/pl/06_DISCORD.md) |
| Configuration reference | [03-configuration](docs/en/03-configuration.md) | [config.example.yaml](config/config.example.yaml) |
| Commands | [04-commands](docs/en/04-commands.md) | [08 Instrukcja dla zespołu](docs/pl/08_INSTRUKCJA_DLA_ZESPOLU.md) |
| Reminders, briefs, reports | [05-reminders-and-reports](docs/en/05-reminders-and-reports.md) | [04 Specyfikacja, rozdz. 3–6](docs/pl/04_SPECYFIKACJA_BOTA.md) |
| Jira setup | [06-jira](docs/en/06-jira.md) | [02 Jira](docs/pl/02_JIRA.md) |
| Plan import | [07-plan-import](docs/en/07-plan-import.md) | [03 Import planu](docs/pl/03_IMPORT_PLANU.md) |
| AI knowledge base | [08-ai-knowledge-base](docs/en/08-ai-knowledge-base.md) | [04 Specyfikacja, rozdz. 7](docs/pl/04_SPECYFIKACJA_BOTA.md) |
| Deployment | [09-deployment](docs/en/09-deployment.md) | [RUNBOOK.pl](RUNBOOK.pl.md) |
| Operations | [RUNBOOK](RUNBOOK.md) | [09 Instrukcja administracyjna](docs/pl/09_INSTRUKCJA_ADMINISTRACYJNA.md) |
| Security and privacy | [10-security-and-privacy](docs/en/10-security-and-privacy.md) | [04 Specyfikacja, rozdz. 8](docs/pl/04_SPECYFIKACJA_BOTA.md) |
| Admin panel | [11-admin-panel](docs/en/11-admin-panel.md) | [10 Panel administratora](docs/pl/10_PANEL_ADMINISTRATORA.md) |
| Development and tests | [12-development](docs/en/12-development.md) | [README.pl](README.pl.md#testy-i-podgląd) |
| FAQ | [13-faq](docs/en/13-faq.md) | – |

## Admin panel

An optional web panel on the server (`docker compose --profile panel up -d panel`, `127.0.0.1:8780` only) to see the
bot's state and change schedules, reminders, people and leads, the AI and the mode without editing YAML, upload and delete
the documents of the knowledge base, review the tasks from Jira and accept or reject proposals from `/add` (the bot carries the changes out, like the
Discord commands). Light and dark themes. Every settings change is validated like the bot does it, logged and reversible. Details:
[docs/en/11-admin-panel.md](docs/en/11-admin-panel.md).

## Using it in your team or company

The source code is public, and AssPainer is free for non-commercial use: private projects, schools, universities, public
institutions and charities. **Companies need a commercial license**, and you get it from us.

You can deploy the bot yourself, or we can help with the setup: the Jira project structure, the service account, the
Discord bot, the server, importing your plan and tuning the reminders to how your team works. Write to us through the
[contact form on the website](https://gamestheory.org/meczydupek/en/#contact) or open an issue in this repository.

## Tech stack

Python 3.12 · discord.py · httpx · pydantic · APScheduler · SQLite · holidays · openpyxl · Docker Compose ·
Ollama (optional, Compose profile `ai`) · numpy, pypdf, python-docx (AI) · pytest (the suite runs without Jira or Discord), ruff.

## Repository layout

| Path | Contents |
|---|---|
| `app/` | the bot: Jira client, reminder rules, scheduler, messages, Discord commands, SQLite store |
| `app/ai/` | Ollama client (streaming, `keep_alive`), document and Jira index, assistant |
| `tools/` | plan import and update in Jira, labels |
| `scripts/` | message preview, samples, deployment package, token helper |
| `tests/` | tests on fake Jira and Discord (no network) |
| `deploy/` | installation: Linux, or Windows with WSL2; autostart |
| `START_BOT--en.bat`, `STOP_BOT--en.bat` | start and stop on a Windows server with a double-click; step by step: [START_STOP_GUIDE--en.txt](START_STOP_GUIDE--en.txt). Polish versions end with `--pl` |
| `docs/` | documentation – [English](docs/en/) and [Polish](docs/pl/) |

## License

[PolyForm Noncommercial 1.0.0](LICENSE): you may read, run, change and share the code for any non-commercial purpose.

| Who | License |
|---|---|
| Private use, hobby projects, study, research | free |
| Schools, universities, public research organisations, public institutions, charities | free, however they are funded |
| Companies, and any other commercial use | a commercial license from us: [write to us](https://gamestheory.org/meczydupek/en/#contact) |

The table is a summary; the terms in [LICENSE](LICENSE) apply.
