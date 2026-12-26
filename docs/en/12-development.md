# 12. Development and tests

[Documentation index](../README.md) · Polish counterpart: [README.pl – Testy i podgląd](../../README.pl.md#testy-i-podgląd)

## Set-up

```bash
python3.12 -m venv .venv
. .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
python scripts/testy.py         # everything at once, in parallel: tests, translations, common mistakes (under a minute)
```

The same step by step: `python -m pytest` (no network, no Jira, no Discord), `python -m app.i18n_check` and `python -m ruff check`
(mistakes, not style; rules in `ruff.toml`). One file: `python scripts/testy.py tests/test_core.py`. GitHub runs all of them after every
change and builds the Docker image (`.github/workflows/tests.yml`).

The tests run on fake Jira and Discord objects and on the sample plan in `data/plan_seed.json`.

## What is tested

- Plan ID recognition from titles; who is responsible (assignee, `do-przypisania`, `liderzy`, `zespol`, area lead,
  coordinator fallback).
- Working days and Polish holidays (including 24 December), moving reminders off days off, escalation levels.
- Schedules: brief time before the meeting, weekly jobs, scheduled switch to `live`.
- Commands: permissions, argument formats (`MM/YYYY`, `DD/MM/YYYY`, windows), Jira calls they make.
- The content filter on Polish and English text (money, rates, hours, contracts) and the neutral refusal.
- Languages: every text has an English translation with the same fields, English command and option names, no
  Polish left in English messages (`tests/test_i18n.py`).
- AI: document reading, chunking, retrieval, streaming updates, "model loading" notice, limits – with a fake Ollama.
- Config validation (exactly one coordinator, time formats, the sample config) and masking of secrets.
- Jira client: pagination, retry after HTTP 429, no repeated POST after a server error, no token in error messages,
  bulk edits without e-mail notifications; discovery of types and statuses by name and category.
- The Windows desktop shortcut to the panel (`tests/test_panel_shortcut.py`): needs PowerShell, otherwise skipped; it never touches your
  real desktop.

## Seeing messages without sending them

```bash
python scripts/preview.py --od 01/12/2026 --dni 62          # Markdown file, day by day, from the sample plan
python scripts/preview.py --zrodlo jira --dni 14            # from your Jira (needs JIRA_TOKEN)
python scripts/preview.py --dni 14 --jezyk en               # the same messages in English
python scripts/probka.py                                    # one sample of every message kind
python scripts/probka.py --wyslij                           # …sent to the coordinator's DMs (needs DISCORD_TOKEN)
```

## Other scripts

| Script | Purpose |
|---|---|
| `scripts/paczka.py` | builds the deployment package `dist/meczydupek_<date>.zip` (only committed files the server needs, no secrets) |
| `scripts/tokeny.py` | a small window to paste the Jira and Discord tokens into `.env`, test them and store the token expiry date |
| `tools/jira_seed.py` | plan import and sync ([plan import](07-plan-import.md)) |
| `tools/etykiety.py` | bot labels in Jira according to the plan (dry run; `--zapisz` writes) |

## Code map

See [overview – architecture](01-overview.md#architecture). Entry point: `python -m app.main`. Logic that does not need
Discord lives outside `app/bot.py` (mostly `app/actions.py`, `app/rules.py`, `app/service.py`), which is why it can be
tested without a network.

## Conventions

- User-facing texts are written in Polish inside `tr("…")` (or `N_("…")` for constants) with named fields
  (`tr("… {date}").format(date=…)`, never f-strings); the English version lives in `app/i18n_en.py`.
  `python -m app.i18n_check` lists missing translations and Polish strings outside `tr()`.
- Dates `DD/MM/YYYY`, time zone from `timezone` (default Europe/Warsaw).
- Types and statuses by ID and category, never by display name.
- No feature that tracks hours, estimates, money or contracts.
- Library versions pinned in `requirements*.txt`; image versions pinned in `Dockerfile` and `docker-compose.yml`.
- Small commits with clear messages.

## Contributing

Issues and pull requests are welcome. Please keep the scope rules above, add tests for behaviour changes and run
`python scripts/testy.py` before opening a pull request.

The project is published under [PolyForm Noncommercial 1.0.0](../../LICENSE), and companies get a commercial license from
us. By opening a pull request you agree that your contribution may be distributed under both.
