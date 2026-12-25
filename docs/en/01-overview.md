# 1. Overview and architecture

[Documentation index](../README.md) · Polish counterpart: [04 Specyfikacja bota](../pl/04_SPECYFIKACJA_BOTA.md)

## What AssPainer is

AssPainer (*Męczydupek* in Polish) is a Discord bot for a project team whose work is planned in Jira Cloud. It does
three jobs:

1. **Keeps deadlines visible.** Reminders, escalation of overdue work, a brief before the weekly meeting, a Friday
   summary and a daily report of plan changes for the coordinator.
2. **Makes Jira easy to keep up to date.** Slash commands on Discord change statuses, add comments, ideas and new tasks
   in Jira on the user's behalf, through one service account.
3. **Answers questions about the project.** A local language model searches Jira and the team's documents and answers
   with sources. Nothing is sent to an outside AI service.

It was built for, and is used every day by, a research and development project team. Everything that was specific to
that team (names, plan, identifiers) is removed from this public repository; the plan in `data/plan_seed.json` is a
fictional sample.

## Design principles

- **Task management only.** The bot deals with what has to be done, who is responsible, who supports, in which time
  window, what is decided and what is open. It has no fields, reports or commands for hours, estimates, story points,
  time tracking, money, rates, budgets or contracts. Questions about those get one neutral answer: *"Tym się nie
  zajmuję – pilnuję tylko zadań i terminów."* ("I don't deal with that – I only look after tasks and deadlines.")
- **People change the plan, the bot follows it.** Dates and assignees are changed by people in Jira. The bot changes
  statuses on request, adds ideas, comments and new tasks (which wait for acceptance), and reports every change of dates
  and people to the coordinator.
- **Quiet by default.** At most one private digest per person per day, only in working hours on working days, and only
  when there is something to say. Every scheduled message can be moved or switched off.
- **Your data stays with you.** The bot runs on your server. The AI runs on your server. The only outside services are
  Jira and Discord, which you already use.
- **Readable for the whole team.** Overdue details are private (person, lead, coordinator); the channel only gets
  counts.

## Roles

| Role | Who | What the bot does for them |
|---|---|---|
| Team member | everyone in `people` in the config, or with the team role on Discord | reminders about their own items, commands, AI questions |
| Support | people in the Jira field "Wsparcie" (Support) of an item | sees the item in `/my-tasks`, may change its status, gets decision reminders |
| Area lead | per plan area, in `leaders` (e.g. `R4: Michał`) | escalations of overdue and blocked items in their area, news about new tasks and date requests |
| Coordinator | exactly one person with `role: koordynacja` | bot administrator: admin commands, technical messages, Friday report, plan changes report. In our setup the coordinator has no tasks and gets no task reminders (`coordinator_messages`). |

## Concepts

**Plan IDs.** Every Jira item title starts with an ID from the plan: tasks `R1-02 …`, `P8-03 …`, `ORG-05 …`,
`PR-01 …`; decisions `Z33 …` (agreed), `U3 …` (to be agreed in the team), `A1 …` (to be agreed with a partner),
`S6 …` (to be checked); subtasks `a) …`. The bot recognises items by these IDs, and the prefix tells it which area – and
which lead – an item belongs to. Items added later without a plan ID are recognised by their Jira key (`PROJ-170`).

**Issue types.** Epic (a result area), Task, Subtask, Decision (`Decyzja`), Idea (`Pomysł`). Decisions and ideas are
custom types; their names are set in `jira.custom_names`.

**Statuses.** One workflow for all types: Ideas → To do → In progress → Blocked → Done. In code, types and statuses are
recognised by ID and status category, never by display name, because names depend on the Jira interface language.

**Window.** Start date and due date of an item. Reminders are counted from both.

**Modes.** `shadow` – every message goes only to the coordinator, marked "[do: name]" (to: name); `live` – messages go
to the people they are for. The mode set by `/admin-mode` or by `live_from` is stored in the bot database and wins over
`mode` in the config.

## Architecture

```mermaid
flowchart TB
  subgraph Compose["Docker Compose on your server"]
    direction TB
    Main["app/main.py<br/>start-up, wiring"]
    Sched["app/scheduler.py<br/>APScheduler jobs"]
    Svc["app/service.py<br/>state: items, people, mode"]
    Rules["app/rules.py · calendar_pl.py<br/>reminders, escalation, working days"]
    Msg["app/messages.py · reports.py<br/>texts, summaries, XLSX"]
    BotD["app/bot.py · actions.py<br/>Discord commands"]
    Store[("SQLite<br/>sent reminders, leave, mode, AI log")]
    AI["app/ai/<br/>index, assistant, Ollama client"]
    Filter["app/content_filter.py<br/>scope guard"]
    Main --> Sched --> Svc
    Svc --> Rules --> Msg
    BotD --> Svc
    Svc --> Store
    BotD --> AI
    Msg --> Filter
    AI --> Filter
  end
  Ollama["Ollama container<br/>(profile ai)"]
  Jira["Jira Cloud REST API v3"]
  Discord["Discord gateway + REST"]
  AI --> Ollama
  Svc -- "poll every 10 min" --> Jira
  BotD -- "write on command" --> Jira
  BotD <--> Discord
```

| Module | Responsibility |
|---|---|
| `app/jira_client.py` | REST client for Jira Cloud (`/rest/api/3/search/jql`, transitions, comments, links), retries on HTTP 429 with `Retry-After`. Shared with the plan import tool. |
| `app/discovery.py` | Finds issue types, statuses, fields (start date, Support) and link types by ID and category. |
| `app/model.py`, `app/plan.py`, `app/people.py` | Items, plan IDs, who is responsible (assignee → plan → area lead → whole team). |
| `app/rules.py`, `app/calendar_pl.py` | Pure functions: which reminder is due on which working day, escalation levels, public holidays (`holidays`, country `schedule.holidays_country`, default PL). |
| `app/scheduler.py` | Jobs: Jira sync, daily jobs, weekly summary, brief, heartbeat, scheduled switch to `live`, nightly backup (03:15), nightly AI reindex (02:00). |
| `app/messages.py`, `app/reports.py` | Message texts, summaries, plan change report, weekly XLSX export. |
| `app/i18n.py`, `app/i18n_en.py` | Language of the installation (`language: pl/en`): texts are written in Polish in the code and translated with `tr()`; English command and option names. |
| `app/bot.py`, `app/actions.py` | Slash commands; `actions.py` holds the logic independently of Discord, so it is fully testable. |
| `app/store.py` | SQLite: sent reminders (no duplicates after restart), leave, mode, AI question log with retention. |
| `app/ai/` | Document reading (`.md`, `.txt`, `.docx`, `.xlsx`, `.pdf`), chunking and embeddings in SQLite + numpy, retrieval, the assistant, the Ollama client with streaming and `keep_alive`. |
| `app/content_filter.py` | Blocks money, rates, working hours and contracts in outgoing texts, indexed fragments and AI answers. |
| `app/healthcheck.py` | Heartbeat file checked by the Compose healthcheck. |

## Data flow

1. Every `jira.poll_minutes` (default 10) the bot reads the project: items with key, title, type, status (ID and
   category), assignee, Support, start date, due date, labels, parent, links, last change. Commands that write to Jira
   update the bot's state immediately.
2. Daily, weekly and meeting jobs compute what to send from that state, the plan file (`data/plan_seed.json`: who is
   responsible for unassigned items, milestones, stages) and the store (what was already sent, who is on leave).
3. Messages are checked by the content filter and sent: privately, on the bot channel, or – in `shadow` mode – only to
   the coordinator.
4. With AI on, Jira items are indexed every night at 02:00 and approved documents on `/admin-reindex`. Questions are
   answered from the index by the model in Ollama.

## What the bot never does

- Change dates or assignees on its own (it only asks via a comment and a label – `/reschedule`).
- Delete anything in Jira.
- Let the AI change anything: the model has no tools, and its answers never trigger actions.
- Talk about money, rates, hours, estimates or contracts.
- Open a port on your server.
