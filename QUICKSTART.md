# Quick start

**[Website](https://gamestheory.org/meczydupek/en/)** · **[Live demo](https://gamestheory.org/meczydupek/en/demo/)** ·
**[Documentation](docs/README.md)** · **[Polski](QUICKSTART.pl.md)**

Three ways in: look at it in a minute, try it on your own computer in five minutes, or set it up for your team in
about an hour.

| | Time | You need |
|---|---|---|
| [1. See it](#1-see-it-1-minute) | 1 minute | a browser |
| [2. Try it on your computer](#2-try-it-on-your-computer-5-minutes) | 5 minutes | Python 3.12 – no Jira, no Discord |
| [3. Set it up for your team](#3-set-it-up-for-your-team-about-an-hour) | about an hour | Jira Cloud, a Discord server, a machine with Docker |

## 1. See it (1 minute)

- **[Live demo of the admin panel](https://gamestheory.org/meczydupek/en/demo/)** – the real panel with a fictional
  team: overview, tasks waiting for approval, schedule, message preview, light and dark theme. Nothing is saved.
- **[Examples on the website](https://gamestheory.org/meczydupek/en/)** – the meeting brief, a reminder, an answer
  from the local AI and a Jira update, with the bot's real texts.

## 2. Try it on your computer (5 minutes)

The preview runs the bot's own scheduling code on the sample plan and writes every message it would send to a
Markdown file. It needs no Jira, no Discord and no tokens, and sends nothing.

```bash
git clone https://github.com/caspar-11-code/meczydupek.git
cd meczydupek
python -m venv .venv
. .venv/bin/activate                     # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
MECZYDUPEK_CONFIG=config/config.demo.yaml python scripts/preview.py --dni 14
```

On Windows PowerShell, the last line is:

```powershell
$env:MECZYDUPEK_CONFIG = "config/config.demo.yaml"; python scripts/preview.py --dni 14
```

Open the file it names (`data/podglad_<date>.md`): the private start lists, reminders before a deadline, the brief
before the team meeting, the Friday summary and escalations to area leads, day by day for 14 days, with the recipient
of each message. The sample plan belongs to a fictional team of five; its task titles are in Polish. Add `--jezyk pl`
for the bot in Polish.

Run the test suite the same way: `python -m pytest` (it needs no Jira or Discord either).

## 3. Set it up for your team (about an hour)

Most of the hour is clicking through Atlassian and Discord settings. Each step links to the full guide.

| # | Step | Details |
|---|---|---|
| 1 | **Jira project:** a team-managed Kanban project, two extra work types (Decision, Idea), statuses Ideas and Blocked, a people field Support, estimation off. | [Getting started §1](docs/en/02-getting-started.md#1-jira-project), [Jira setup](docs/en/06-jira.md) |
| 2 | **Service account and token:** a service account with access to the project, an API token with scopes (up to 365 days), the site's cloudId. | [Getting started §2](docs/en/02-getting-started.md#2-service-account-and-token) |
| 3 | **Discord bot:** a private application, no privileged intents, scopes `bot` and `applications.commands`, a channel for the bot, IDs of the server, the channel and the people. | [Getting started §3](docs/en/02-getting-started.md#3-discord-bot) |
| 4 | **Configuration:** `config/config.yaml` with `language: en`, the Jira site, Discord IDs, people and area leads; tokens only in `.env`. | [Configuration reference](docs/en/03-configuration.md) |
| 5 | **Your plan (optional):** describe it in `data/plan_seed.json`, then dry run → create → check. | [Plan import](docs/en/07-plan-import.md) |
| 6 | **Start** on a machine that runs 24/7 (Linux with Docker, or Windows with WSL2). | [Deployment](docs/en/09-deployment.md) |

```bash
cp config/config.example.yaml config/config.yaml   # fill in the fields marked "……"
cp .env.example .env                               # JIRA_TOKEN=… and DISCORD_TOKEN=…
python tools/jira_seed.py                          # optional: dry run of the plan import
docker compose up -d --build                       # the bot starts in shadow mode
docker compose logs -f bot
```

### Check it in shadow mode, then go live

In `shadow` mode everything goes only to the coordinator, marked with who it is for.

1. `/admin-status` – version, mode, last Jira read, token validity.
2. `/admin-preview days:7` – what the bot would send in the next seven days.
3. Watch a few working days. When the messages look right: `/admin-mode live` (or set `live_from` in the config).
   At the switch every person gets one private list of their open tasks and decisions.
4. Tell the team: `/help` in Discord lists the commands ([full list](docs/en/04-commands.md)).

### Optional extras

- **Local AI** (`/ask`, `/suggest`): `docker compose --profile ai up -d --build`, then pull the models –
  [AI knowledge base](docs/en/08-ai-knowledge-base.md). No project data leaves your server.
- **Admin panel** in the browser: create an account with
  `docker compose --profile panel run --rm panel python -m app.panel.konto dodaj admin`, start it with
  `docker compose --profile panel up -d panel` and open `http://localhost:8780` (remotely through an SSH tunnel) –
  [admin panel](docs/en/11-admin-panel.md).
- **A panel shortcut on the Windows desktop.** On a WSL2 server `START_BOT--en.bat` creates it once the panel is running. Without that
  file, run this in PowerShell in the bot folder: `powershell -ExecutionPolicy Bypass -File deploy\skrot_panelu.ps1`. The script finds
  the port itself, checks that the panel answers and puts "AssPainer panel" with the bot's icon on the desktop.

## You are done when

- [ ] `/admin-status` shows a recent Jira read and the token's expiry date.
- [ ] `/admin-preview` lists the messages you expect, for the right people.
- [ ] The coordinator got the start message and the shadow copies look right.
- [ ] The team knows `/help`, `/my-tasks`, `/done` and `/add`.

## Stuck?

- [Troubleshooting in the runbook](RUNBOOK.md#troubleshooting) and the [FAQ](docs/en/13-faq.md).
- Would you rather have us set it up? Write through the
  [contact form on the website](https://gamestheory.org/meczydupek/en/#contact).
