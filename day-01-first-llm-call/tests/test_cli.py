"""End-to-end CLI tests run as subprocesses against the offline demo chain."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def run_cli(*args: str, env_extra: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    for key in list(env):
        if key.startswith(("OPENROUTER_", "LLM_", "GEMINI_")):
            env.pop(key, None)
    env["PYTHONPATH"] = str(ROOT)
    if env_extra:
        env.update(env_extra)
    return subprocess.run(
        [sys.executable, "-m", "llm_note", *args],
        cwd=str(ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )


class CliTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db = str(Path(self._tmp.name) / "notes.sqlite3")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_ask_demo_saves_note_and_reports_fallback(self) -> None:
        result = run_cli("--db", self.db, "ask", "--demo", "What is an API?")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("An API", result.stdout)
        self.assertIn("Saved note #1", result.stdout)
        self.assertIn("demo-backup", result.stdout)
        self.assertIn("demo-primary", result.stdout)
        self.assertTrue(Path(self.db).exists())

        listed = run_cli("--db", self.db, "list")
        self.assertEqual(listed.returncode, 0)
        self.assertIn("What is an API?", listed.stdout)

        shown = run_cli("--db", self.db, "show", "1")
        self.assertEqual(shown.returncode, 0)
        self.assertIn("# What is an API?", shown.stdout)

        stats = run_cli("--db", self.db, "stats")
        self.assertEqual(stats.returncode, 0)
        self.assertIn("Notes: 1", stats.stdout)
        self.assertIn("Calls: 2 (1 ok, 1 failed)", stats.stdout)

    def test_ask_json_mode(self) -> None:
        result = run_cli("--db", self.db, "--log-level", "INFO", "ask", "--demo", "--json", "Why JSON?")
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["id"], 1)
        self.assertEqual(payload["provider"], "demo-backup")
        self.assertTrue(payload["fallback_used"])
        self.assertEqual([a["ok"] for a in payload["attempts"]], [False, True])
        self.assertIsNone(payload["prompt_tokens"])

    def test_ask_without_key_exits_with_config_error(self) -> None:
        result = run_cli("--db", self.db, "ask", "No key here?")
        self.assertEqual(result.returncode, 4)
        self.assertIn("OPENROUTER_API_KEY", result.stderr)
        self.assertEqual(result.stdout, "")

    def test_show_missing_note_exits_with_error(self) -> None:
        result = run_cli("--db", self.db, "show", "42")
        self.assertEqual(result.returncode, 1)
        self.assertIn("no note with id 42", result.stderr)

    def test_list_on_empty_database(self) -> None:
        result = run_cli("--db", self.db, "list")
        self.assertEqual(result.returncode, 0)
        self.assertIn("No notes yet", result.stdout)

    def test_log_level_info_emits_json_lines_on_stderr(self) -> None:
        result = run_cli("--db", self.db, "--log-level", "INFO", "ask", "--demo", "log test")
        self.assertEqual(result.returncode, 0)
        events = [json.loads(line) for line in result.stderr.strip().splitlines()]
        names = [event["event"] for event in events]
        self.assertIn("llm_call_failed", names)
        self.assertIn("llm_call_ok", names)
        failed = next(e for e in events if e["event"] == "llm_call_failed")
        self.assertEqual(failed["provider"], "demo-primary")
        ok = next(e for e in events if e["event"] == "llm_call_ok")
        self.assertEqual(ok["provider"], "demo-backup")


if __name__ == "__main__":
    unittest.main()
