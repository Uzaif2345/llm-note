"""Command line interface: ask, list, show, stats."""
from __future__ import annotations

import argparse
import json
import os
import sys

from . import __version__
from .client import AllProvidersFailed, Completion, LLMClient
from .config import DEFAULT_DB, DEFAULT_SYSTEM, load_env_files
from .logging_utils import setup_logging
from .providers import ConfigError, build_providers
from .storage import NoteStore

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_CONFIG = 4
EXIT_PROVIDERS = 5


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="llm-note",
        description="Ask an LLM from the terminal, keep a searchable notebook of answers, "
        "and see what your calls cost in tokens and time.",
    )
    parser.add_argument("--version", action="version", version=f"llm-note {__version__}")
    parser.add_argument(
        "--db",
        default=None,
        help=f"SQLite database path (default: $LLM_NOTE_DB or ./{DEFAULT_DB})",
    )
    parser.add_argument(
        "--log-level", default="WARNING", choices=["DEBUG", "INFO", "WARNING", "ERROR"]
    )
    sub = parser.add_subparsers(dest="command", required=True)

    ask = sub.add_parser("ask", help="ask a question and save the answer as a note")
    ask.add_argument("question", nargs="+")
    ask.add_argument(
        "--demo",
        action="store_true",
        help="offline demo: the primary provider simulates an outage, then a demo provider answers",
    )
    ask.add_argument("--json", action="store_true", help="print the result as JSON")
    ask.add_argument("--system", default=DEFAULT_SYSTEM, help="system prompt to send")
    ask.add_argument("--max-tokens", type=int, default=400)

    list_cmd = sub.add_parser("list", help="list recent notes")
    list_cmd.add_argument("-n", "--limit", type=int, default=10)
    list_cmd.add_argument("--search", default=None, help="filter by text in question or answer")

    show = sub.add_parser("show", help="show one note in full")
    show.add_argument("id", type=int)

    sub.add_parser("stats", help="usage and reliability summary from the call log")
    return parser


def _meta_line(note_id: int, completion: Completion) -> str:
    if completion.prompt_tokens is not None and completion.completion_tokens is not None:
        total = completion.prompt_tokens + completion.completion_tokens
        tokens = f"{total:,} tokens ({completion.prompt_tokens}+{completion.completion_tokens})"
    else:
        tokens = "tokens n/a (demo)"
    return (
        f"Saved note #{note_id} — {completion.provider}/{completion.model}, "
        f"{tokens}, {completion.latency_ms} ms"
    )


def _cmd_ask(args: argparse.Namespace, store: NoteStore, parser: argparse.ArgumentParser) -> int:
    question = " ".join(args.question).strip()
    if not question:
        parser.error("the question cannot be empty")
    try:
        providers = build_providers(demo=args.demo)
    except ConfigError as error:
        print(f"error: {error}", file=sys.stderr)
        return EXIT_CONFIG

    client = LLMClient(providers, system=args.system, max_tokens=args.max_tokens)
    try:
        completion = client.ask(question)
    except AllProvidersFailed as error:
        for attempt in error.attempts:
            store.record_call(
                question, attempt.provider, attempt.model, False,
                attempt.error, attempt.latency_ms, None, None,
            )
        print(f"error: {error}", file=sys.stderr)
        return EXIT_PROVIDERS

    for attempt in completion.attempts:
        store.record_call(
            question, attempt.provider, attempt.model, attempt.ok, attempt.error,
            attempt.latency_ms, attempt.prompt_tokens, attempt.completion_tokens,
        )
    note_id = store.add_note(
        question, completion.text, completion.provider, completion.model,
        completion.prompt_tokens, completion.completion_tokens, completion.latency_ms,
    )

    if args.json:
        print(json.dumps(
            {
                "id": note_id,
                "question": question,
                "answer": completion.text,
                "provider": completion.provider,
                "model": completion.model,
                "prompt_tokens": completion.prompt_tokens,
                "completion_tokens": completion.completion_tokens,
                "latency_ms": completion.latency_ms,
                "fallback_used": completion.fallback_used,
                "attempts": [
                    {
                        "provider": attempt.provider,
                        "ok": attempt.ok,
                        "error": attempt.error,
                        "latency_ms": attempt.latency_ms,
                    }
                    for attempt in completion.attempts
                ],
            },
            indent=2,
        ))
        return EXIT_OK

    print(completion.text)
    print()
    print(_meta_line(note_id, completion))
    if completion.failed_attempts:
        failures = ", ".join(
            f"{attempt.provider} — {attempt.error}" for attempt in completion.failed_attempts
        )
        print(f"Earlier attempt(s) failed: {failures}. {completion.provider} answered.")
    return EXIT_OK


def _cmd_list(args: argparse.Namespace, store: NoteStore) -> int:
    notes = store.list_notes(limit=max(1, args.limit), search=args.search)
    if not notes:
        print('No notes yet. Ask something: python3 -m llm_note ask "your question"')
        return EXIT_OK
    print(f"{'ID':>4}  {'CREATED (UTC)':<19}  {'PROVIDER':<12}  QUESTION")
    for note in notes:
        question = " ".join(note.question.split())
        if len(question) > 66:
            question = question[:63] + "..."
        created = note.created_at[:19].replace("T", " ")
        print(f"{note.id:>4}  {created:<19}  {note.provider:<12}  {question}")
    return EXIT_OK


def _cmd_show(args: argparse.Namespace, store: NoteStore) -> int:
    note = store.get_note(args.id)
    if note is None:
        print(f"error: no note with id {args.id}", file=sys.stderr)
        return EXIT_ERROR
    print(f"# {note.question}")
    print()
    print(note.answer)
    print()
    print(
        f"-- note #{note.id} -- {note.created_at} / {note.provider}/{note.model} / "
        f"{note.latency_ms} ms"
    )
    return EXIT_OK


def _cmd_stats(store: NoteStore) -> int:
    stats = store.stats()
    print(f"Notes: {stats['notes']}")
    print(f"Calls: {stats['calls']} ({stats['ok_calls']} ok, {stats['failed_calls']} failed)")
    print(
        f"Tokens: {stats['prompt_tokens']:,} prompt + "
        f"{stats['completion_tokens']:,} completion"
    )
    average = stats["avg_latency_ms"]
    if average is None:
        print("Average latency: n/a")
    else:
        print(f"Average latency (successful calls): {float(average):.0f} ms")
    rows = stats["by_provider"]
    if rows:
        print("By provider:")
        for row in rows:
            tokens = row["prompt_tokens"] + row["completion_tokens"]
            noun = "call" if row["calls"] == 1 else "calls"
            print(
                f"  {row['provider']:<12} {row['calls']:>3} {noun}, {row['ok_calls']} ok, "
                f"{tokens:,} tokens"
            )
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    setup_logging(args.log_level)
    load_env_files()
    db_path = args.db or os.environ.get("LLM_NOTE_DB") or DEFAULT_DB
    store = NoteStore(db_path)

    if args.command == "ask":
        return _cmd_ask(args, store, parser)
    if args.command == "list":
        return _cmd_list(args, store)
    if args.command == "show":
        return _cmd_show(args, store)
    if args.command == "stats":
        return _cmd_stats(store)
    parser.error(f"unknown command: {args.command}")
    return 2
