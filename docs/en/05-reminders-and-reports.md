# 5. Reminders, briefs and reports

[Documentation index](../README.md) · Polish counterpart: [04 Specyfikacja bota, rozdz. 3–6](../pl/04_SPECYFIKACJA_BOTA.md)

Everything here is driven by `schedule` and `reminders` in the config ([reference](03-configuration.md)). Examples
show the English texts (`language: en`); with `language: pl` the bot writes the same in Polish.

## Working days and hours

- Messages go out only on **working days** – Monday to Friday without public holidays (library `holidays`, country
  `schedule.holidays_country`, default `PL`; in Poland 24 December is a day off since 2025) – and within `schedule.working_hours` (default 08:00–18:00), in
  `timezone` (default Europe/Warsaw).
- A "before" reminder that falls on a day off moves to the previous working day; an "after due" one moves to the next.
- `/away` pauses reminders for a person between two dates.
- Another country: `schedule.holidays_country: GB` (any country code the `holidays` library knows).

## What the bot sends, and when

| When | What | Where | Config |
|---|---|---|---|
| before the weekly meeting | brief: what is going on, what to discuss | channel | `team_meeting`, `meeting_brief_before` |
| weekly (Fri 14:00) | summary of the week; full report | channel; coordinator | `weekly_summary` |
| daily (08:00), only when something changed | plan changes report | coordinator | `plan_changes_report`, `coordinator_messages.team_reports` |
| daily (09:00), optional | one digest per person: due soon, starting, overdue, decisions | private | `daily_digest` |
| weekly (Mon 08:30), optional | week overview | channel | `weekly_overview` |
| first working day of the month, with the digest | the person's tasks active this month | private | `daily_digest` |
| on switching to `live` | one-time list of each person's open items | private | `/admin-mode live`, `live_from` |
| when something concerns you | a block in your area, a date request, a new task for you or to accept, your proposal rejected in the admin panel | private | – |
| before the Jira token expires | 30, 14, 7 days before | coordinator | `reminders.token_expiry_days` |

## The meeting brief

Posted `meeting_brief_before` minutes before `team_meeting` (never earlier than the start of working hours). Skipped
on a day off and when the meeting has already started (e.g. after a restart). One message, in points:

- **Now:** days to the end of the current stage; counts of items in progress, done since the last meeting, overdue,
  blocked; due dates until the next meeting (with people); how many more are due later this month; what starts.
- **To discuss:** decisions due within 14 days (also overdue ones, with titles), overdue and blocked tasks (no names),
  new tasks waiting for acceptance, new ideas, the next milestone.

> *Team meeting today at 17:00 – a short brief (08/12/2026):*
> *- Days to the end of stage E1 (31/01/2027): 54.*
> *- Now: in progress 4, done since the last meeting 3, overdue 1, blocked 0.*
> ***To discuss:***
> *- Decisions due by 22/12/2026: U9 “Sample matter to agree” (due 08/12/2026), …*
> *- Next milestone: 12/2026 – Milestone 3*
> *Details: /my-tasks · /decisions · /summary*

## The daily digest (optional)

At most **one private message per person per day**, only if there is something to say:

- tasks due in 7 calendar days, in 2 working days and today (`task_before_due_days`, `task_before_due_workdays`);
- tasks starting on the next working day (`task_before_start_workdays`);
- overdue tasks not in the Done category (escalation below);
- open decisions where the person is the assignee or in Support: 7 days and 1 working day before the due date; after
  the due date once a week, on Monday.

> *Hi Bartek! A nudge from AssPainer for 22/12/2026:*
> ***Deadlines:***
> *• ORG-01 “Module prototype” – due 31/12/2026 (in 9 days)*
> ***Decisions:***
> *• U17 “Sample matter to agree” – due 31/12/2026*
> *Done? /done ORG-01 · Something blocking? /blocked ORG-01 <description>*
> *Need a different deadline? /reschedule ORG-01 <MM/YYYY> <reason>*

Subtasks do not get their own reminders; they show in `/my-tasks` and `/task`.

## Escalation of overdue tasks

Counted in working days from the due date; part of the daily digest.

| Day | What happens |
|---|---|
| 1–2 | reminder in the digest (level 1, neutral) |
| 3 (`overdue_leader_after_workdays`) | level 2 (firm, with a bit of humour) and a one-time message to the area lead |
| 7 (`overdue_coordinator_after_workdays`) | the coordinator is told (if `coordinator_messages.reminders`); afterwards weekly in the Friday report |

> *AssPainer won't let go 🙂 Michał, status as of 06/01/2027:*
> ***Overdue:***
> *• R1-01 “Requirements specification” – due 31/12/2026, that's 3 working days overdue*
> *Done? /done R1-01 · Something blocking? /blocked R1-01 <description>*
>
> *In the R1 lead's digest – **For the lead:** • R1: R1-01 “Requirements specification” (Michał) – 3 working days
> overdue, status not changed.*

A **Blocked** item does not escalate to the person – it goes to the lead and the coordinator with the reason.

Who is "responsible": the Jira assignee. If empty: for labels `do-przypisania` (to be assigned) and `liderzy` (leads
together) – the people named in the plan file; for `zespol` – the whole team; otherwise the area lead, and if the lead
is the coordinator – the whole team. Label `przypomnij-raz` (remind once): no reminders at all, except one for the
coordinator on the first working day of the month before the due month.

## Weekly summary and reports

- **Channel, Friday:** done this week (transitions to Done), obsolete items separately (since 0.8.0, only when there are any), overdue – counts per area, blocked – count, new ideas,
  new tasks waiting for acceptance, decisions due next week. Details of overdue items are never posted on the channel
  (`public_overdue_details: false`).
- **Coordinator, Friday:** the same plus details of overdue and blocked items.
- **Coordinator, daily, only when something changed:** changed start and due dates, assignees and Support, new and
  closed items, obsolete items (since 0.8.0), rejected proposals (since 0.7.0), decision status changes. `/admin-announce` posts a short version on the channel.
- **XLSX, Friday:** `data/exports/plan_YYYY-MM-DD.xlsx` (ID, key, title, epic, responsible, support, start, due,
  status; decisions on a second sheet). No hours, ever.

## Modes

- `shadow`: every message goes to the coordinator only, marked "[to: Bartek]". Start here.
- `live`: normal delivery. Switch with `/admin-mode live` or a scheduled `live_from`. The stored mode wins over `mode`
  in the config. Back: `/admin-mode shadow`.

## When a private message cannot be delivered

If someone has blocked direct messages from server members, the bot mentions them on the channel without details
("@Bartek – you have a reminder, type /my-tasks") and tells the coordinator.

## Tone

Short, concrete, friendly – in English or Polish (`language`); light humour allowed, never mean. At most one emoji per message. Dates as
DD/MM/YYYY. Links to Jira items.

## Check before it goes out

- `/admin-preview days:14` – what the bot will send in the next 14 days.
- `python scripts/preview.py --od 01/12/2026 --dni 62` – the same as a Markdown file, day by day, from the plan file
  (`--zrodlo jira` for live Jira data, `--bez-zmian` assumes nobody changes any status, `--jezyk en` in English).
- `python scripts/probka.py` – sample messages of every kind (`--wyslij` sends them to the coordinator's DMs).
