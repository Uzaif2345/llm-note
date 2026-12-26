"""Configuration and .env loading."""
from __future__ import annotations

import os
from pathlib import Path

DEFAULT_BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_MODEL = "openrouter/free"
DEFAULT_DB = "notes.sqlite3"
DEFAULT_SYSTEM = (
    "You are a concise, accurate study assistant. "
    "Answer in plain text, no Markdown headings, at most 150 words."
)
DEFAULT_TIMEOUT = 45.0
DEFAULT_RETRIES = 2
DEFAULT_BACKOFF = 0.5


def read_dotenv(path: Path) -> None:
    """Load KEY=VALUE lines from a .env file into os.environ. Existing env values win."""
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and value and key not in os.environ:
            os.environ[key] = value


def load_env_files() -> None:
    """Load .env from the current directory, then from the project root."""
    read_dotenv(Path.cwd() / ".env")
    read_dotenv(Path(__file__).resolve().parent.parent / ".env")
