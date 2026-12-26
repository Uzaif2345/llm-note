#!/usr/bin/env python3
"""llm-note — ask an LLM from your terminal and save the answer as a Markdown note.

Day 1 of the daily build series. Standard library only, no installs needed.
"""
import argparse
import datetime as dt
import json
import os
import re
import urllib.error
import urllib.request
from pathlib import Path

DEFAULT_BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_MODEL = "openrouter/free"
DEFAULT_SYSTEM = (
    "You are a concise, accurate study assistant. "
    "Answer in plain text, no Markdown headings, at most 150 words."
)
DEMO_ANSWER = (
    "An API (application programming interface) is a way for one program to ask "
    "another program for something over the web. For an LLM API, you send a "
    "request containing your prompt as JSON, and the service sends back the "
    "model's answer as JSON. The key in your request identifies your account; "
    "keep it in an environment variable or a .env file instead of in your code."
)


def read_dotenv(path: Path) -> None:
    """Load KEY=VALUE lines from a .env file into os.environ (existing values win)."""
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip().strip('"').strip("'")
        if key and value and key not in os.environ:
            os.environ[key] = value


def slugify(text: str, limit: int = 40) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug[:limit].rstrip("-") or "note"


def ask_llm(question: str, *, base_url: str, model: str, api_key: str, system: str, timeout: int = 60) -> str:
    """Send one chat-style request to an OpenAI-compatible endpoint and return the reply text."""
    url = base_url.rstrip("/") + "/chat/completions"
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": question},
        ],
    }
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        detail = error.read().decode("utf-8", errors="replace")[:400]
        raise SystemExit(f"Request failed ({error.code}): {detail}")
    except urllib.error.URLError as error:
        raise SystemExit(f"Could not reach {url}: {error.reason}")
    try:
        return data["choices"][0]["message"]["content"].strip()
    except (KeyError, IndexError, TypeError):
        raise SystemExit("Unexpected response shape:\n" + json.dumps(data)[:400])


def save_note(question: str, answer: str, model: str, notes_dir: Path) -> Path:
    """Write the question and answer to notes/YYYY-MM-DD-slug.md and return the path."""
    now = dt.datetime.now()
    notes_dir.mkdir(parents=True, exist_ok=True)
    path = notes_dir / f"{now:%Y-%m-%d}-{slugify(question)}.md"
    if path.exists():
        path = notes_dir / f"{now:%Y-%m-%d-%H%M}-{slugify(question)}.md"
    stamp = now.astimezone().strftime("%Y-%m-%d %H:%M %Z").strip()
    path.write_text(f"# {question}\n\n_Asked {stamp} · model: {model}_\n\n{answer}\n", encoding="utf-8")
    return path


def main() -> None:
    root = Path(__file__).resolve().parent
    read_dotenv(root / ".env")
    read_dotenv(Path.cwd() / ".env")

    parser = argparse.ArgumentParser(description="Ask an LLM and save the answer as a Markdown note.")
    parser.add_argument("question", nargs="+", help="the question to ask")
    parser.add_argument("--model", default=os.environ.get("LLM_MODEL", DEFAULT_MODEL))
    parser.add_argument("--base-url", default=os.environ.get("LLM_BASE_URL", DEFAULT_BASE_URL))
    parser.add_argument("--notes-dir", default="notes", help="where to save notes (default: ./notes)")
    parser.add_argument("--demo", action="store_true",
                        help="run with a built-in answer; no API key or network needed")
    args = parser.parse_args()

    question = " ".join(args.question).strip()
    if args.demo:
        answer, model_used = DEMO_ANSWER, "demo"
    else:
        api_key = os.environ.get("OPENROUTER_API_KEY", "").strip()
        if not api_key:
            raise SystemExit(
                "OPENROUTER_API_KEY is missing.\n"
                "  1) copy .env.example to .env and paste your key\n"
                "  2) create a free key at https://openrouter.ai/\n"
                "  Or try the demo: python3 llm_note.py --demo \"your question\""
            )
        answer = ask_llm(question, base_url=args.base_url, model=args.model, api_key=api_key, system=DEFAULT_SYSTEM)
        model_used = args.model

    print(answer)
    path = save_note(question, answer, model_used, root / args.notes_dir)
    print(f"\nSaved to {path}")


if __name__ == "__main__":
    main()
