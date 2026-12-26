# 13. FAQ

[Documentation index](../README.md)

**Does it work with Jira Cloud Free?**
Yes. The bot uses an Atlassian service account, which does not take one of the 10 user seats. We run it on Free.

**Jira Server / Data Center?**
Not out of the box: the bot uses the Jira Cloud REST API v3 through `api.atlassian.com` with a service account token.
Adapting the client is possible but not done.

**Slack or Microsoft Teams instead of Discord?**
The code here speaks to Discord. The command logic lives in `app/actions.py`, independent of Discord, so another chat
front-end is a contained piece of work. We connect the bot to Slack, Microsoft Teams or another company tool as an individual
deployment: [write to us](https://gamestheory.org/meczydupek/en/#contact).

**Is the bot in English?**
Yes. Set `language: en` in `config/config.yaml` and the bot speaks English: command names (`/my-tasks`, `/done`,
`/ask` …), replies, reminders, briefs, summaries and AI answers. `language: pl` (the default) makes it Polish
(`/moje`, `/zrobione`, `/zapytaj` …). One language per installation. For AI answers in English, set `ai.llm_model` to a
model that is strong in English. The documentation is in English and Polish.

**Is AI required?**
No. `ai.enabled: false` (the default) gives you reminders, briefs, summaries and commands without any model. Turn AI on
when you have a GPU – or try it on CPU, slower.

**Does it send our data to OpenAI or another AI service?**
No. The model runs in Ollama on your server. The only outside services are Jira and Discord.

**Will the GPU be busy all the time?**
No. The model loads on the first question and is released after `ai.keep_alive` (20 minutes by default) without
questions. Overnight the GPU is free – except for the short Jira reindex at 02:00.

**Can it read our documents?**
Yes – `.md`, `.txt`, `.docx`, `.xlsx`, `.pdf` from one folder, after an admin approves each new file. You upload and delete them in the
[admin panel](11-admin-panel.md) or copy them to the folder yourself. Files with
finance or contract words in the name are skipped, and so are fragments about money or working hours.

**Will it spam the team?**
Only if you configure it to. In our team the bot writes on its own twice a week on the channel (the brief before the
meeting and the Friday summary) and privately only when something concerns you. Daily digests are optional.

**Can people mark tasks done from Discord?**
Yes: `/done`, `/in-progress`, `/blocked`, `/unblock`, and `/obsolete` for things that no longer make sense. They can also add ideas and new tasks, and ask for a new date.
Dates and assignees stay with leads and the coordinator.

**What happens when Jira is down or the token expires?**
The bot keeps working on the last state it read and tells the coordinator (at most every 30 minutes). It reminds about
token expiry 30, 14 and 7 days ahead.

**Does it track hours or budgets?**
No, by design. It refuses such questions neutrally and filters such content out of messages and AI answers.

**Is there a web interface?**
Yes, an optional admin panel for the administrator (local only, `127.0.0.1:8780`, reached through an SSH tunnel):
[11-admin-panel](11-admin-panel.md). Without it you configure `config/config.yaml` and use `/admin-*` commands.

**Can you set it up for us?**
Yes, we can help with the setup: Jira structure, service account, Discord bot, server, plan import, reminder tuning.
Write to us through the [contact form](https://gamestheory.org/meczydupek/en/#contact) or open an issue in the repository.

**Is there a website?**
Yes: [https://gamestheory.org/meczydupek/en/](https://gamestheory.org/meczydupek/en/) (English) and [https://gamestheory.org/meczydupek/](https://gamestheory.org/meczydupek/) (Polish), with a live demo of the
messages and commands in both languages.

**License?**
[PolyForm Noncommercial 1.0.0](../../LICENSE). Private use, schools, universities, public institutions and charities: free.
Companies need a commercial license from us: write to us through the
[contact form](https://gamestheory.org/meczydupek/en/#contact).
