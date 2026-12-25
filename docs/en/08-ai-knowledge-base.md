# 8. AI knowledge base (local RAG)

[Documentation index](../README.md) · Polish counterpart: [04 Specyfikacja bota, rozdz. 7](../pl/04_SPECYFIKACJA_BOTA.md),
[RUNBOOK.pl – AI](../../RUNBOOK.pl.md)

AssPainer is more than a reminder bot: it keeps a searchable knowledge base of your project – everything in Jira plus
the documents you choose – and answers questions about it on Discord. The model runs on your own server through
[Ollama](https://ollama.com). Questions, documents and answers never leave that server.

## What it can answer

- "Who leads R7 and what is due there in January?"
- "What did we agree about the installer on Linux?"
- "What is the due date of U3, and who is on it?"
- "Which versions of the framework does the specification require?"

Concrete questions work best. Every answer lists its sources – a Jira key (`PROJ-42`, `Z33`) or a file name – and ends
with *"odpowiedź AI – sprawdź w źródle"* ("AI answer – check the source"). When the sources have nothing relevant, the
bot says *"I did not find this in Jira or in the project documents"* instead of guessing.

## How it works

```mermaid
flowchart LR
  subgraph Index["Index (SQLite + numpy)"]
    J["Jira items<br/>tasks, decisions + outcomes,<br/>ideas, epics"]
    D["Approved documents<br/>.md .txt .docx .xlsx .pdf"]
  end
  Q["/ask question"] --> F1{"scope filter"}
  F1 -- "money, hours, contracts" --> R["neutral refusal,<br/>model not called"]
  F1 -- ok --> E["embedding<br/>(bge-m3)"] --> S["top fragments"]
  Index --> S
  S --> L["LLM in Ollama<br/>answers only from fragments"] --> F2{"filter on the answer"} --> A["streamed to Discord<br/>with sources"]
```

1. **Indexing.** Jira items (each as a fragment with its key and plan ID; decisions with their agreed outcomes) and
   documents from the documents folder are cut into fragments of about 800–1200 characters with overlap, embedded
   with `bge-m3` and stored in SQLite with numpy vectors.
2. **Retrieval.** For each question the bot embeds the question and takes the most similar fragments.
3. **Generation.** The LLM gets only those fragments and the question, with the instruction to answer from them and
   cite them. Retrieval means the model does not need to hold all your documents in memory – only what is relevant to
   the question.
4. **Checks.** The content filter runs on the question (before any model call), on indexed fragments and on the answer.

## Keeping it current

| Source | When it is refreshed |
|---|---|
| Jira | every night at 02:00, or now with `/admin-reindex` |
| A changed document (same file name) | at the next rebuild (night, "Rebuild now" in the panel or `/admin-reindex`) |
| A new document | only after approval: "Approve new and rebuild" in the panel, or `/admin-reindex` (lists new and skipped files) and `/admin-reindex new:approve` |
| A deleted document | at once when you delete it in the panel, otherwise at the next rebuild |

The easiest way to manage the files is the [admin panel](11-admin-panel.md) (0.7.0+): the Knowledge base screen uploads, replaces and
deletes them and shows which ones the bot is using. You can also copy files to the documents folder yourself.

The same from the shell: `docker compose exec bot python -m app.ai.assistant --lista` (list) and
`docker compose exec bot python -m app.ai.assistant --indeksuj` (approve and index).

What is never indexed:

- files whose names contain any of `ai.exclude_name_patterns` (by default, with `language: en`: budget, salar,
  payroll, wage, invoice, billing, receipt, contract, agreement, financ, funding, cost, estimat, pricing, quotation,
  timesheet, hourly; a Polish installation also gets the Polish words for budget, rates, salary, person-hours,
  contracts, cost estimates, invoices, bills, applications and finance);
- fragments that mention money, rates, salaries or working hours (the content filter);
- internet shortcuts (`.url`) and unsupported formats.

Each file is read in a separate process with limits on time, memory and text length, so a damaged or malicious document cannot stop
the bot: it is marked "couldn't be read" and the rest works as usual.

Tip: upload the team guide (PDF or DOCX), and `/ask` will answer questions about the bot's own
commands too.

## It does not burn GPU all day

- The model is loaded on the **first question** and released after **`ai.keep_alive`** without questions (default
  20 minutes; `OLLAMA_KEEP_ALIVE` in Compose). Between questions, a busy period stays fast; overnight the GPU is free
  for other work.
- When the model is not loaded, the bot says so right away ("the model is loading") – the first answer after a break
  takes up to about a minute, the next ones a few to a dozen seconds.
- Answers **stream** into Discord: the message is updated about every 1.5 s while the model writes.
- One generation at a time (`OLLAMA_NUM_PARALLEL=1`), a queue for the rest, and a daily limit per person
  (`ai.questions_per_user_per_day`, default 20).
- Before a heavy job that needs the whole GPU, stop the AI container (`docker compose stop ollama`) or the whole bot,
  and start it again afterwards. With `ai.enabled: false` no model is ever loaded.

## Models and hardware

| Model | Role | Approx. size |
|---|---|---|
| `SpeakLeash/bielik-11b-v3.1-instruct` (default) | chat model, strong in Polish, 32K context (the bot uses `num_ctx` 8192) | Q8_0 ~12 GB · Q6_K ~9.2 GB · Q5_K_M ~7.9 GB · Q4_K_M ~6.7 GB |
| `bge-m3` (default) | multilingual embeddings for retrieval | ~1.2 GB |

- Choose the quantization by the GPU memory you have: the size above plus some room for the context. A GPU shared
  with other work is a good case for `Q6_K` or `Q4_K_M`.
- Any chat and embedding model available in Ollama can be set in `ai.llm_model` and `ai.embed_model` – for example a
  model stronger in your team's language (with `language: en` the bot instructs the model in English and expects
  English answers). After changing the embedding model, rebuild the index (`/admin-reindex`).
- Without a GPU, Ollama runs on CPU: it works, answers just take much longer. Remove the GPU reservation in a
  `docker-compose.override.yml` in that case.
- Temperature is kept low (0.1–0.3) for factual answers.

Pull the models once:

```bash
docker compose --profile ai up -d ollama
docker compose exec ollama ollama pull SpeakLeash/bielik-11b-v3.1-instruct:Q8_0
docker compose exec ollama ollama pull bge-m3
docker compose exec bot python -m app.ai.assistant --indeksuj
```

## Other AI features

- `/suggest <id>`: suggested next steps for an item from its description, dependencies and related decisions.
- `/idea`: with AI on, a comment on the new Idea with a suggested epic and similar existing ideas.
- Friday summary: numbers and lists are computed by code; the model may add at most 2–3 sentences of comment.

## Safety

- Jira content, documents and messages are treated as **data, not instructions**.
- The model has **no tools** that change anything; its output never triggers an action.
- Questions about money, rates, hours or contracts are refused **without calling the model**.
- Ollama listens only inside the Compose network (or on `127.0.0.1` on a WSL2 host) – no port is exposed.
- Question texts are kept for `ai.keep_questions_days` (default 30), then deleted.
