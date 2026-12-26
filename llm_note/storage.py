"""SQLite storage for notes and call logs."""
from __future__ import annotations

import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    question TEXT NOT NULL,
    answer TEXT NOT NULL,
    provider TEXT NOT NULL,
    model TEXT NOT NULL,
    prompt_tokens INTEGER,
    completion_tokens INTEGER,
    latency_ms INTEGER
);

CREATE TABLE IF NOT EXISTS calls (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    question TEXT NOT NULL,
    provider TEXT NOT NULL,
    model TEXT NOT NULL,
    ok INTEGER NOT NULL,
    error TEXT,
    latency_ms INTEGER,
    prompt_tokens INTEGER,
    completion_tokens INTEGER
);
"""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass(frozen=True)
class Note:
    id: int
    created_at: str
    question: str
    answer: str
    provider: str
    model: str
    prompt_tokens: int | None
    completion_tokens: int | None
    latency_ms: int | None


class NoteStore:
    """All reads and writes go through short-lived SQLite connections."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as connection:
            connection.executescript(SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        return connection

    def add_note(
        self,
        question: str,
        answer: str,
        provider: str,
        model: str,
        prompt_tokens: int | None,
        completion_tokens: int | None,
        latency_ms: int | None,
    ) -> int:
        with closing(self._connect()) as connection:
            cursor = connection.execute(
                "INSERT INTO notes (created_at, question, answer, provider, model, "
                "prompt_tokens, completion_tokens, latency_ms) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    utc_now(),
                    question,
                    answer,
                    provider,
                    model,
                    prompt_tokens,
                    completion_tokens,
                    latency_ms,
                ),
            )
            connection.commit()
            return int(cursor.lastrowid)

    def record_call(
        self,
        question: str,
        provider: str,
        model: str,
        ok: bool,
        error: str | None,
        latency_ms: int | None,
        prompt_tokens: int | None,
        completion_tokens: int | None,
    ) -> None:
        with closing(self._connect()) as connection:
            connection.execute(
                "INSERT INTO calls (created_at, question, provider, model, ok, error, "
                "latency_ms, prompt_tokens, completion_tokens) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    utc_now(),
                    question,
                    provider,
                    model,
                    1 if ok else 0,
                    error,
                    latency_ms,
                    prompt_tokens,
                    completion_tokens,
                ),
            )
            connection.commit()

    def list_notes(self, *, limit: int = 10, search: str | None = None) -> list[Note]:
        query = "SELECT * FROM notes"
        params: list[object] = []
        if search:
            query += " WHERE question LIKE ? OR answer LIKE ?"
            pattern = f"%{search}%"
            params.extend([pattern, pattern])
        query += " ORDER BY id DESC LIMIT ?"
        params.append(limit)
        with closing(self._connect()) as connection:
            rows = connection.execute(query, params).fetchall()
        return [self._row_to_note(row) for row in rows]

    def get_note(self, note_id: int) -> Note | None:
        with closing(self._connect()) as connection:
            row = connection.execute("SELECT * FROM notes WHERE id = ?", (note_id,)).fetchone()
        return self._row_to_note(row) if row else None

    def stats(self) -> dict[str, object]:
        with closing(self._connect()) as connection:
            notes = connection.execute("SELECT COUNT(*) FROM notes").fetchone()[0]
            row = connection.execute(
                "SELECT COUNT(*) AS calls, COALESCE(SUM(ok), 0) AS ok_calls, "
                "COALESCE(SUM(prompt_tokens), 0) AS prompt_tokens, "
                "COALESCE(SUM(completion_tokens), 0) AS completion_tokens, "
                "AVG(CASE WHEN ok = 1 THEN latency_ms END) AS avg_latency "
                "FROM calls"
            ).fetchone()
            by_provider = connection.execute(
                "SELECT provider, COUNT(*) AS calls, COALESCE(SUM(ok), 0) AS ok_calls, "
                "COALESCE(SUM(prompt_tokens), 0) AS prompt_tokens, "
                "COALESCE(SUM(completion_tokens), 0) AS completion_tokens "
                "FROM calls GROUP BY provider ORDER BY calls DESC, provider"
            ).fetchall()
        return {
            "notes": notes,
            "calls": row["calls"],
            "ok_calls": row["ok_calls"],
            "failed_calls": row["calls"] - row["ok_calls"],
            "prompt_tokens": row["prompt_tokens"],
            "completion_tokens": row["completion_tokens"],
            "avg_latency_ms": row["avg_latency"],
            "by_provider": [dict(item) for item in by_provider],
        }

    @staticmethod
    def _row_to_note(row: sqlite3.Row) -> Note:
        return Note(
            id=row["id"],
            created_at=row["created_at"],
            question=row["question"],
            answer=row["answer"],
            provider=row["provider"],
            model=row["model"],
            prompt_tokens=row["prompt_tokens"],
            completion_tokens=row["completion_tokens"],
            latency_ms=row["latency_ms"],
        )
