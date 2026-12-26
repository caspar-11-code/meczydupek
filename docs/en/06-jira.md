# 6. Jira setup

[Documentation index](../README.md) · Polish counterpart: [02 Jira](../pl/02_JIRA.md)

## Plan and site

- **Jira Cloud Free works.** It allows up to 10 users. The bot uses a **service account**, which does not take a
  user seat. Atlassian organisations get a small number of free service accounts.
- On Free, permissions are simplified (everyone can edit everything) and e-mail notifications are limited. That is
  exactly why reminders come from the bot, and why the bot reports every change of dates and people to the
  coordinator.
- The new Jira interface says "space" for project, "work item" for issue and "work type" for issue type – same things.

## Project

- Team-managed project, Kanban template. Any key (examples: `PROJ`).
- Timeline: on; dependencies on the timeline: on if available; backlog: off; estimation (story points): off; time
  tracking: not used.

## Work types

| Type | Purpose | Parent |
|---|---|---|
| Epic | a result area or group of tasks (`R1`, `R2`, …, `ORG`, a decisions epic) | – |
| Task | a task from the plan (`R1-01 …`) or a new one added by the team | epic |
| Subtask | a point of a list (`a) …`) | task |
| Decyzja (Decision) | an agreement (`Z…`) or an open matter: `U…` to agree in the team, `A…` to agree with a partner, `S…` to check | the decisions epic |
| Pomysł (Idea) | a proposal for later; from `/idea` or by hand | – |

## Statuses (one workflow for all types)

| Status | Category | Meaning |
|---|---|---|
| Pomysły (Ideas) | To do | an idea waits for review |
| Do zrobienia (To do) | To do | planned, not started |
| W toku (In progress) | In progress | going on; for decisions: being agreed or waiting for confirmation |
| Zablokowane (Blocked) | In progress | something blocks it – reason in a comment |
| Gotowe (Done) | Done | done; for decisions: agreed |

The bot recognises types and statuses by ID and category, so system names may be in any interface language. Only the
custom names (Decision, Idea, Ideas, Blocked, Support) are configured in `jira.custom_names`, or fixed by ID in
`jira.ids`. The defaults follow `language`: Polish names (above) with `pl`, English names with `en`.

## Fields

- **Title** starts with the plan ID (`R1-02 …`, `U3 …`, `Z33 …`, subtasks `a) …`). Do not change IDs.
- **Assignee** = responsible. Left empty when:
  - the plan names two candidates – label `do-przypisania` (to be assigned);
  - the leads are responsible together – label `liderzy`;
  - it is a matter for the whole team – label `zespol`.
- **Wsparcie (Support)** – supporting people (people field, multiple).
- **Start date and due date** – the item's window.
- **Description** – from the plan, plus a line with the original plan window (for comparison later).
- **Links** – "blocks": dependencies (the predecessor blocks the successor); "relates to": decision ↔ task.
- Not used: estimation, story points, time tracking. Priority stays default.

## Labels the bot uses

| Label | Meaning |
|---|---|
| `do-przypisania` | assignee to be chosen; the bot reminds the candidates from the plan |
| `liderzy` | the area leads are responsible together |
| `zespol` | the whole team is responsible |
| `przypomnij-raz` | "remind once": no reminders or reviews; one reminder for the coordinator in the month before the due month |
| `do-akceptacji` | a new task from `/add`, waiting for `/accept` |
| `prosba-o-przesuniecie` | a date change request from `/reschedule` |
| `ustalone`, `do-potwierdzenia`, `do-ustalenia`, `do-sprawdzenia`, `partner` | decision state and kind |
| `odrzucone` | an idea that was closed without becoming a task, or (since 0.7.0) a proposal from `/add` rejected in the admin panel – the bot no longer shows that task |
| `nieaktualne` | "obsolete" (since 0.8.0): a task or decision that no longer makes sense, closed with `/obsolete` or in the admin panel. Status Done with this label; the bot does not count it as done. On an open task the label alone changes nothing |
| `etap-…`, `przedluzenie` | plan stages the window falls into |

`tools/etykiety.py` sets the bot labels in Jira according to the plan (dry run by default, `--zapisz` to write).

## Team rules that make the bot useful

- The responsible person changes the status of their item – in Jira or with a bot command.
- Start date, due date and assignee are changed by the area lead or the coordinator. The bot reports every such change.
- New task: a lead adds it in Jira, or anyone uses `/add` – it then waits with `do-akceptacji` until someone in the
  team uses `/accept`. A proposal the team does not take is rejected by an administrator in the admin panel: the bot
  closes it (Done + `odrzucone`, a comment with the login and the reason if one is given), deletes nothing and sends a
  message to the person who proposed it if they are in the bot configuration with a Discord ID. Since 0.8.1 they also get one when a proposal is closed right away as Done or obsolete. To bring a proposal back: in Jira, remove `odrzucone`, add `do-akceptacji` and move the task to To Do.
- A task or decision that no longer makes sense (since 0.8.0): `/obsolete <id> <reason>` or "Mark as obsolete" in the admin
  panel. Directly in Jira: the label `nieaktualne`, status Done and the reason in a comment. To go back: `/in-progress <id>`,
  or in Jira remove the label and move it to In progress.
- Ideas go to the Ideas column; a lead turns an idea into a task or closes it (Done + `odrzucone`).
- Decisions: write the outcome in a comment and move to Done. A new agreement is a new Decision with the next number.

## Useful filters

Type, status and field names in JQL depend on the interface language – check them in your Jira.

- Mine, open: `project = PROJ AND (assignee = currentUser() OR Wsparcie = currentUser()) AND statusCategory != Done ORDER BY duedate`
- This month: `project = PROJ AND type = Zadanie AND statusCategory != Done AND "Start date" <= endOfMonth() AND duedate >= startOfMonth() ORDER BY duedate`
- Overdue: `project = PROJ AND statusCategory != Done AND duedate < startOfDay() ORDER BY duedate`
- Open decisions: `project = PROJ AND type = Decyzja AND statusCategory != Done ORDER BY duedate`
- Blocked: `project = PROJ AND status = Zablokowane`
- Ideas: `project = PROJ AND status = Pomysły ORDER BY created DESC`

## Service account and token

- admin.atlassian.com → Directory → Service accounts. Access: the Jira app and membership in your project.
- Token with scopes, valid at most 365 days. The bot needs to read and write work items (with comments and links),
  read users, read project configuration and fields. Classic scopes: `read:jira-work`, `write:jira-work`,
  `read:jira-user`. If the form shows only granular scopes, choose the equivalents; anything missing shows up in the
  first connection test.
- API base for service account tokens: `https://api.atlassian.com/ex/jira/{cloudId}/rest/api/3/…`, header
  `Authorization: Bearer <token>`. cloudId: `https://<site>.atlassian.net/_edge/tenant_info`.
- Put the expiry date in `jira.token_expires`. Rotation: [RUNBOOK](../../RUNBOOK.md#jira-token-once-a-year).

## How the bot talks to Jira

- Search with `/rest/api/3/search/jql` (the current endpoint), every `jira.poll_minutes`.
- Writes: transitions (status), comments in Atlassian Document Format, labels, new issues, links.
- HTTP 429: waits for `Retry-After` and retries. HTTP 401/403: a private message to the coordinator (at most every
  30 minutes), and the bot keeps working on the last state it read.
- Bulk changes made by the tools are sent without e-mail notifications, so a plan update does not flood inboxes or
  exhaust the daily notification limit of the Free plan.
