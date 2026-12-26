"""Storage tests: notes, search, call log, stats."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from llm_note.storage import NoteStore


class NoteStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.store = NoteStore(Path(self._tmp.name) / "notes.sqlite3")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _add(self, question: str, answer: str = "answer", provider: str = "primary") -> int:
        return self.store.add_note(question, answer, provider, "test/model", 10, 5, 120)

    def test_add_and_get_note(self) -> None:
        note_id = self._add("What is a token?", "A piece of text.")
        note = self.store.get_note(note_id)
        self.assertIsNotNone(note)
        assert note is not None
        self.assertEqual(note.question, "What is a token?")
        self.assertEqual(note.answer, "A piece of text.")
        self.assertEqual(note.provider, "primary")
        self.assertEqual(note.prompt_tokens, 10)
        self.assertEqual(note.completion_tokens, 5)
        self.assertEqual(note.latency_ms, 120)
        self.assertRegex(note.created_at, r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+00:00$")

    def test_list_notes_is_newest_first_and_limited(self) -> None:
        self._add("first question")
        self._add("second question")
        self._add("third question")
        notes = self.store.list_notes()
        self.assertEqual([n.question for n in notes], ["third question", "second question", "first question"])
        self.assertEqual([n.question for n in self.store.list_notes(limit=2)], ["third question", "second question"])

    def test_search_matches_question_or_answer(self) -> None:
        self._add("How does HTTP work?", "Requests and responses.")
        self._add("What is SQLite?", "A small embedded database.")
        by_question = self.store.list_notes(search="SQLite")
        by_answer = self.store.list_notes(search="embedded")
        self.assertEqual([n.question for n in by_question], ["What is SQLite?"])
        self.assertEqual([n.question for n in by_answer], ["What is SQLite?"])
        self.assertEqual(self.store.list_notes(search="nothing-matches"), [])

    def test_get_missing_note_returns_none(self) -> None:
        self.assertIsNone(self.store.get_note(999))

    def test_stats_aggregates_calls_and_providers(self) -> None:
        self.store.record_call("q1", "primary", "m1", True, None, 100, 10, 5)
        self.store.record_call("q1", "primary", "m1", False, "HTTP 500", 50, None, None)
        self.store.record_call("q1", "backup", "m2", True, None, 300, 20, 7)
        self._add("q1")
        stats = self.store.stats()
        self.assertEqual(stats["notes"], 1)
        self.assertEqual(stats["calls"], 3)
        self.assertEqual(stats["ok_calls"], 2)
        self.assertEqual(stats["failed_calls"], 1)
        self.assertEqual(stats["prompt_tokens"], 30)
        self.assertEqual(stats["completion_tokens"], 12)
        self.assertEqual(stats["avg_latency_ms"], 200.0)
        by_provider = {row["provider"]: row for row in stats["by_provider"]}
        self.assertEqual(by_provider["primary"]["calls"], 2)
        self.assertEqual(by_provider["primary"]["ok_calls"], 1)
        self.assertEqual(by_provider["backup"]["calls"], 1)

    def test_stats_on_empty_database(self) -> None:
        stats = self.store.stats()
        self.assertEqual(stats["calls"], 0)
        self.assertEqual(stats["notes"], 0)
        self.assertIsNone(stats["avg_latency_ms"])
        self.assertEqual(stats["by_provider"], [])


if __name__ == "__main__":
    unittest.main()
