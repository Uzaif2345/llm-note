# llm-note — a resilient LLM client and a notebook of answers

Day 1 of the daily build series (advanced standard). Part of [daily-builds](https://github.com/Uzaif2345/daily-builds).

## The problem

Calling an LLM from a script is easy — until the free tier rate-limits you, a model goes down or a network call times out, and your script simply crashes. Anyone shipping an AI feature needs three things a toy script doesn't have: **retries**, **a fallback when the provider fails**, and **a record of what every call cost in tokens and time**.

This is a small, dependency-free answer to that: a CLI that asks an LLM and keeps a searchable notebook of answers, while logging every attempt — provider, model, latency, tokens, error — into SQLite.

## What it does

- **`ask`** — sends a question to an LLM and saves the answer as a note (question, answer, provider, model, tokens, latency)
- **Provider chain with fallback** — OpenRouter primary; any OpenAI-compatible second provider can be added by env; each provider is tried in order until one answers
- **Retries with exponential backoff** on transient errors (`429`, `5xx`, `408`, network); permanent errors (`401`, `400`) skip straight to the next provider
- **Call log + `stats`** — every attempt is recorded in SQLite; `stats` reports call count, failure rate, tokens and average latency per provider
- **Searchable notes** — `list --search` filters by question or answer; `show <id>` prints one in full
- **Structured logs** — JSON lines on stderr, so stdout stays clean for answers and `--json`
- **Offline `--demo`** — a simulated primary outage then a demo answer; shows the whole fallback path with no key and no network

## Architecture

```
                 ┌──────────────────────┐
  question, CLI  │  cli.py              │   ask · list · show · stats
  flags, --json  │  argument parsing    │
                 └──────────┬───────────┘
                            │ LLMClient.ask(question)
                 ┌──────────▼───────────┐
                 │  client.py           │── retry loop per provider
                 │  LLMClient           │   (exponential backoff on retryable errors)
                 └──────────┬───────────┘
                            │ for each provider in order
                 ┌──────────▼───────────┐
                 │  providers.py        │   OpenRouter (OpenAI-compatible HTTP)
                 │  build_providers()   │   optional fallback provider from env
                 │  demo providers      │   DemoProvider / FailingDemoProvider (offline)
                 └──────────┬───────────┘
                            │ HTTP POST .../chat/completions
                            ▼
                    the LLM API (e.g. OpenRouter free models)

  every attempt ──▶ storage.py ──▶ SQLite: notes, calls
```

- `config.py` loads `.env` files and defaults.
- `client.py` owns retries and fallback; it returns an attempt history with the answer.
- `storage.py` has two tables: `notes` (the notebook) and `calls` (one row per attempt).
- `logging_utils.py` formats JSON logs to stderr.

## Quick start

Needs Python 3.10+; **no `pip install`** — standard library only (tested on Python 3.12).

```bash
# 1. run the offline demo — works with no key and no network
python3 -m llm_note ask --demo "What is an API?"

# 2. use a real (free) provider
cp .env.example .env        # paste a free OpenRouter key from https://openrouter.ai/
python3 -m llm_note ask "Explain what a token is in an LLM, in two sentences"

# 3. browse what you've collected
python3 -m llm_note list
python3 -m llm_note list --search token
python3 -m llm_note show 1
python3 -m llm_note stats
```

`--db path.sqlite3` (before the subcommand) picks the database; `LLM_NOTE_DB` does the same by env. `--json` on `ask` prints the full result as JSON.

### Adding a fallback provider

Point the fallback variables at any OpenAI-compatible endpoint:

```bash
LLM_FALLBACK_NAME=fallback
LLM_FALLBACK_BASE_URL=https://api.example.com/v1
LLM_FALLBACK_MODEL=some-model
LLM_FALLBACK_API_KEY=your_second_key
```

If the primary fails, the client moves to the next provider automatically.

### Run the tests

```bash
python3 -m unittest discover      # 25 tests: providers, retries, fallback, storage, CLI
```

The provider tests spin up a local scripted HTTP server — no network, no keys.

## Sample run

Real output of the offline demo (the first line is the JSON log on stderr; the answer, note and stats are on stdout):

```
$ python3 -m llm_note --db demo.sqlite3 ask --demo "What is an API?"

{"ts": "2026-12-26T12:48:07.641+00:00", "level": "WARNING", "logger": "llm_note.client", "event": "llm_call_failed", "provider": "demo-primary", "model": "demo", "attempt": 1, "retryable": false, "latency_ms": 0, "error": "simulated outage (demo)"}
An API (application programming interface) is a way for one program to ask another program for something over the web. For an LLM API you send your prompt as JSON over HTTP and the service sends the model's answer back as JSON. The key in the request identifies your account, so it belongs in a .env file, never in the code you push.

Saved note #1 — demo-backup/demo, tokens n/a (demo), 0 ms
Earlier attempt(s) failed: demo-primary — simulated outage (demo). demo-backup answered.

$ python3 -m llm_note --db demo.sqlite3 list
  ID  CREATED (UTC)        PROVIDER      QUESTION
   1  2026-12-26 12:48:07  demo-backup   What is an API?

$ python3 -m llm_note --db demo.sqlite3 stats
Notes: 1
Calls: 2 (1 ok, 1 failed)
Tokens: 0 prompt + 0 completion
Average latency (successful calls): 0 ms
By provider:
  demo-backup    1 call, 1 ok, 0 tokens
  demo-primary   1 call, 0 ok, 0 tokens
```

## Exit codes

| Code | Meaning |
| --- | --- |
| 0 | success |
| 1 | note not found (or another runtime error) |
| 2 | bad command-line usage (argparse) |
| 4 | no provider configured — missing API key |
| 5 | every provider in the chain failed |

## Design choices and trade-offs

- **Standard library only** (`urllib`, `sqlite3`, `argparse`, `logging`): zero installs, every line auditable. Trade-off: no streaming, no async, no SDK conveniences.
- **Provider chain, not a framework**: each provider is a ~70-line class; fallback is a plain loop over a list. Trade-off: no provider-specific features or streaming.
- **Retry only what can heal**: `408/409/425/429/5xx` and network errors are retried; `401/400` are not, so a bad key doesn't burn attempts or time.
- **Everything recorded**: provider, model, latency, tokens and error for every attempt go to SQLite, so reliability and usage questions are one `stats` call away. Trade-off: hand-written SQL rather than an ORM.
- **stdout is for results, stderr is for logs**: the CLI is pipeline-friendly; `--json` gives machine-readable output.
- **Offline by design**: `--demo` runs a two-provider chain where the first fails, so the fallback code path is visible with no key and no network — and the tests mock the HTTP server the same way.

## Limitations

- Free-tier models and limits change over time; the default `openrouter/free` routes across free endpoints and may not always pick the strongest model.
- One-shot Q&A only — no conversation threads yet.
- Search uses SQL `LIKE`, good for hundreds of notes, not a search engine.
- Token counts rely on the provider's `usage` field; some endpoints omit it (shown as missing), and the offline demo has no token counts.
- Single-user SQLite; not meant for concurrent writers.

## What's next

- Conversation threads: keep the last few turns in a `messages` table.
- A response cache keyed by question + model to cut duplicate spend.
- `--provider` flag to pick a specific provider, plus a Gemini-native provider.
- A small HTML report built from the `stats` data.

## Files

```
llm_note/
  __main__.py       python -m llm_note entry point
  cli.py            ask / list / show / stats
  client.py         retries, fallback, attempt history
  providers.py      OpenAI-compatible provider, demo providers, build_providers()
  storage.py        SQLite notes and call log
  config.py         defaults, .env loader
  logging_utils.py  JSON logs on stderr
tests/
  test_client.py    provider, retry, fallback and config tests (mock HTTP server)
  test_storage.py   SQLite store tests
  test_cli.py       end-to-end CLI tests (subprocess, demo chain)
  helpers.py        scripted mock HTTP server
.env.example        env template
```
