Day 1 of my daily build series — and the problem I picked is one every AI feature hits sooner or later: the LLM call fails.

Rate limit. Timeout. A provider goes down. A toy script just crashes there.

So today's build is llm-note: a small Python client that doesn't.

What it does:

- asks an LLM a question and saves the answer in a searchable SQLite notebook
- retries transient failures (429, 5xx, network) with exponential backoff, and skips permanent ones (401, 400) instead of burning attempts
- falls back to a second OpenAI-compatible provider when the first is down
- logs every attempt — provider, model, latency, tokens, error — and `stats` turns that into a reliability and usage summary
- runs fully offline with `--demo`, which simulates a provider outage so you can watch the fallback work
- ships with 25 unit tests, including a scripted mock HTTP server for the retry and fallback paths

The whole thing is Python standard library: no frameworks, no pip installs.

Why I built it this way: most real AI engineering isn't the prompt — it's what happens around the call when things go wrong. Retries, fallbacks, logs and costs come before clever models.

Day 2 tomorrow.

#BuildInPublic #Python #LLM #AI #SoftwareEngineering
