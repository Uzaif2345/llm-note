# llm-note — your first LLM call from the terminal

Day 1 of the daily build series. A tiny Python CLI that asks an LLM a question, prints the answer, and saves it as a Markdown note — using only the standard library.

**Why this one first:** the step from *using* an LLM in a chat box to *calling* it from your own code is the doorway to every AI project after it. This project crosses that line with as little machinery as possible.

## What you'll learn

- What an API key is and why it belongs in a `.env` file, never in your code
- What a chat completion request actually is: one HTTP `POST`, JSON in, JSON out
- How the OpenAI-compatible `/chat/completions` format works across providers
- How to read a response, pull out the model's text, and save it somewhere useful
- Why a `--demo` mode keeps a project runnable even before you have a key

## Try it

**No key? Run the demo first — it works offline.**

```bash
python3 llm_note.py --demo "What is an API?"
```

**With a real key:**

```bash
cp .env.example .env          # then paste your key into .env
python3 llm_note.py "Explain what a token is in an LLM, in two sentences"
```

Get a free key from OpenRouter (the default provider) at <https://openrouter.ai/> — the model `openrouter/free` routes to models with free endpoints. Any OpenAI-compatible endpoint works too:

```bash
python3 llm_note.py --base-url https://api.example.com/v1 --model some-model "your question"
```

## Sample output

```
An API (application programming interface) is a way for one program to ask another program for something over the web. For an LLM API, you send a request containing your prompt as JSON, and the service sends back the model's answer as JSON. The key in your request identifies your account; keep it in an environment variable or a .env file instead of in your code.

Saved to notes/2026-12-26-what-is-an-api.md
```

And the note it wrote:

```markdown
# What is an API?

_Asked 2026-12-26 17:20 PKT · model: demo_

An API (application programming interface) is a way for one program to ask ...
```

## How it works

| Step | Where it is in `llm_note.py` | What happens |
| --- | --- | --- |
| Read the key | `read_dotenv()` | `KEY=VALUE` lines from `.env` become environment variables |
| Build the request | `ask_llm()` | A JSON body with a `system` message and your question as a `user` message |
| Call the API | `ask_llm()` | `urllib.request` sends a `POST` to `/chat/completions` with `Authorization: Bearer <key>` |
| Read the answer | `ask_llm()` | `data["choices"][0]["message"]["content"]` |
| Save it | `save_note()` | Writes `notes/YYYY-MM-DD-<slug>.md` and prints the path |

The default system prompt caps answers at 150 words and asks for plain text — short enough to be notes you'll re-read, not essays.

## Files

```
llm_note.py       the whole project
.env.example      copy to .env and add your key
.gitignore        keeps .env and notes/ out of Git
README.md         this page
linkedin-post.md  ready-to-publish LinkedIn caption
```

## Try next

- Change `DEFAULT_SYSTEM` to turn it into a tutor, a code explainer, or a strict JSON-only responder
- Add a `--count 3` option that asks the same question three times
- Add multi-turn: keep the last few messages in a list and send them all
- Swap the print at the end for a small terminal menu
