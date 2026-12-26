# 4. Slash commands

[Documentation index](../README.md) · Polish counterpart: [08 Instrukcja dla zespołu](../pl/08_INSTRUKCJA_DLA_ZESPOLU.md)

The bot speaks one language per installation: `language: en` or `language: pl` in `config.yaml`
([3. Configuration](03-configuration.md#language)). This page uses the English names (`language: en`); the column
**Polish** gives the name the same command has with `language: pl`. Command names, option names, choices, replies,
reminders and AI answers all follow the setting.

Replies are visible only to the person who asked (ephemeral), unless a command is public by nature. Every change in
Jira is made by the service account, with a comment *"via Discord: <name>"*.

Items are referred to by plan ID (`R1-02`, `U3`, `Z33`, `A1`, `S6`) or Jira key (`PROJ-12`). The `id` option has
autocomplete: start typing and the bot suggests matching items.

Who may use the commands: people listed in `people`, or members with the Discord role `discord.team_role`.

## Look things up

| Command | Polish | What it does |
|---|---|---|
| `/my-tasks [range]` | `/moje` | Your items in groups – responsible, subtasks, supporting, decisions. Overdue ones are marked. `range`: `week`, `month` (default), `all`. |
| `/task <id>` | `/zadanie` | Status, people, window (start – due), labels, dependencies (what it depends on, what it blocks), related decisions, subtasks, description, link to Jira. |
| `/decisions` | `/ustalenia` | Open decisions: U (to agree in the team), A (to agree with a partner), S (to check), Z waiting for confirmation – with due dates and people. |
| `/agreed [search]` | `/ustalone` | Closed (agreed) decisions, optionally searched by a word in titles and descriptions. |
| `/summary [range]` | `/podsumowanie` | Summary on demand: `week` (default) or `month`. |
| `/plan` | `/plan` | Links to the board and the timeline in Jira. |
| `/help` | `/pomoc` | Command list. |

## Change status

Allowed for: the responsible person, support, the area lead, the coordinator.

| Command | Polish | Jira effect | Who is told |
|---|---|---|---|
| `/in-progress <id>` | `/wtoku` | status In progress | – |
| `/done <id> [comment]` | `/zrobione` | status Done + comment | area lead; for a proposal from `/add` also the person who made it (since 0.8.1) |
| `/blocked <id> <description>` | `/blokada` | status Blocked + comment with the reason | area lead, coordinator |
| `/unblock <id>` | `/odblokuj` | Blocked → In progress | – |
| `/obsolete <id> <reason>` (since 0.8.0) | `/nieaktualne` | label `nieaktualne`, status Done, comment with the reason | the responsible person and the area lead (for a proposal also the person who made it, since 0.8.1), only when it closes something open |

Works for tasks, subtasks and decisions. Ideas are closed by a lead in Jira, not by `/done`.

**Obsolete is not done.** Use `/obsolete` for a task or a decision that no longer makes sense and nobody will do. In Jira it
sits in Done with the label `nieaktualne`; the bot shows its status as "Obsolete" and leaves it out of "done" in the brief,
the weekly summary, `/agreed` and subtask progress. It also works on something already closed: only the label and the comment
are added. To go back: `/in-progress <id>` (it removes the label).

## Dates

| Command | Polish | Jira effect | Who is told |
|---|---|---|---|
| `/reschedule <id> <month> <reason>` | `/przesun` | Comment + label `prosba-o-przesuniecie` (date change request). The date itself does **not** change – the lead or coordinator decides. `month`: `MM/YYYY`. | area lead, coordinator |

## New things

| Command | Polish | Jira effect | Who is told |
|---|---|---|---|
| `/idea <text>` | `/pomysl` | New Idea (status Ideas) with author and date. With AI on, a comment with a suggested epic and similar ideas. | – |
| `/add <title> [epic] [description] [deadline]` | `/dodaj` | New Task with label `do-akceptacji` (waiting for acceptance), no assignee. `epic`: area prefix (e.g. `R3`, `ORG`) or empty. `deadline`: `DD/MM/YYYY` or `MM/YYYY` (end of month); dates in the past are rejected. | lead of the epic, coordinator |
| `/accept <key> <person> [window]` | `/akceptuj` | Sets the assignee and the window, removes `do-akceptacji`. `window`: `MM/YYYY–MM/YYYY`; empty = from today to the deadline given in `/add`. Anyone in the team may accept. | the new assignee |
| (admin panel only, since 0.7.0) reject a proposal | – | Sets Done, removes `do-akceptacji`, adds `odrzucone`, comments with the panel login and the optional reason. The bot then leaves the task out of its data, reminders and reports (change report: "Rejected"); ideas labelled `odrzucone` stay visible. No Discord command. | the person who proposed it, if in the config with a Discord ID |

Jira labels the bot uses (`do-akceptacji`, `prosba-o-przesuniecie`, `przypomnij-raz`, `zespol`, `nieaktualne`) keep
their names in both languages – they are identifiers, not text for people.

## Time away

| Command | Polish | What it does |
|---|---|---|
| `/away <from> <to> [person]` | `/urlop` | Pauses reminders for you between two dates (`DD/MM/YYYY`). The coordinator may set it for someone else (`person`). |

## AI (when `ai.enabled: true`)

| Command | Polish | What it does |
|---|---|---|
| `/ask <question>` | `/zapytaj` | Answer from Jira and the approved documents, with sources (Jira key or file name) and the note *"(AI answer – check the source)"*. If nothing relevant is found: *"I couldn't find that in Jira or in the project documents."* |
| `/suggest <id>` | `/podpowiedz` | Suggested next steps for an item, based on its description, dependencies and related decisions; marked as suggestions. |

The answer streams into Discord while it is written. If the model is not in GPU memory, the bot first says that it is
loading. Limit: `ai.questions_per_user_per_day` (default 20). The AI never changes anything in Jira. With
`language: en` the model gets its instructions in English and answers in English – pick a model that is good at
English in `ai.llm_model` (see [8. AI knowledge base](08-ai-knowledge-base.md)).

## Admin commands (coordinator)

Visible to Discord server admins; they work for the coordinator only.

| Command | Polish | What it does |
|---|---|---|
| `/admin-status` | `/mdk-status` | Version, mode, language, last Jira read, number of items, token validity, AI state, recent errors. |
| `/admin-sync` | `/mdk-sync` | Read Jira now. |
| `/admin-preview [days]` | `/mdk-podglad` | What the bot will send in the next 1–31 days (default 7). |
| `/admin-announce` | `/mdk-oglos` | Post the latest plan changes on the channel. |
| `/admin-mode <shadow\|live>` | `/mdk-tryb` | Switch mode. Switching to `live` sends everyone a one-time list of their open items. |
| `/admin-reindex [new]` | `/mdk-reindeks` | Rebuild the knowledge base; list new files waiting for approval and skipped files (with the reason). `new:approve` approves the new files and rebuilds. |

## Examples

```
/my-tasks range:week
/done id:R1-01 comment:card table in the working document
/blocked id:R4-02 description:waiting for test data from the partner
/reschedule id:R4-04 month:04/2027 reason:waiting for the specification
/add title:Test the installer on Linux epic:ORG deadline:31/01/2027
/accept key:PROJ-170 person:Michał window:02/2027–03/2027
/away from:21/12/2026 to:02/01/2027
/ask question:who leads R7 and what is due in January?
```

The same with `language: pl`: `/moje zakres:tydzien`, `/zrobione id:R1-01 komentarz:…`,
`/przesun id:R4-04 miesiac:04/2027 powod:…`, `/zapytaj pytanie:…`.

## When a command is refused

| Reply | Why |
|---|---|
| "This bot works only for the PROJ team." | Not in `people` and no team role. |
| "This can be changed by: the responsible person, support, the area lead or the coordinator." | Status commands are limited to people connected with the item. |
| "I don't handle that – I only keep track of tasks and deadlines." | The text touches money, rates, hours, estimates or contracts (checked in Polish and English). |
| "AI is temporarily unavailable – try again later." | Ollama is not running or the GPU is busy. |
