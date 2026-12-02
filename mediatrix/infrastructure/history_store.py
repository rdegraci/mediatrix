"""Append-only conversation history for LLM A and LLM B."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

from mediatrix.domain.conversation_turn import ConversationTurn
from mediatrix.domain.model_side import ModelSide

_SCHEMA = """
CREATE TABLE IF NOT EXISTS conversation_turns (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    side TEXT NOT NULL CHECK (side IN ('a', 'b')),
    submission TEXT NOT NULL,
    reply TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_conversation_turns_side_id
    ON conversation_turns (side, id);
"""


class HistoryStore:
    def __init__(self, path: Path | str) -> None:
        self._path = Path(path)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as connection:
            connection.executescript(_SCHEMA)

    @property
    def path(self) -> Path:
        return self._path

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self._path)
        connection.row_factory = sqlite3.Row
        return connection

    def append(self, turn: ConversationTurn) -> ConversationTurn:
        with closing(self._connect()) as connection, connection:
            cursor = connection.execute(
                "INSERT INTO conversation_turns (side, submission, reply, created_at) VALUES (?, ?, ?, ?)",
                (turn.side.value, turn.submission, turn.reply, turn.created_at.isoformat()),
            )
            turn_id = cursor.lastrowid
            if turn_id is None:
                raise RuntimeError("failed to assign conversation turn id")
        return turn.with_id(turn_id)

    def list_turns(self, side: ModelSide | str) -> list[ConversationTurn]:
        model_side = ModelSide.from_value(side)
        with closing(self._connect()) as connection:
            rows = connection.execute(
                "SELECT id, submission, reply, created_at FROM conversation_turns WHERE side = ? ORDER BY id ASC",
                (model_side.value,),
            ).fetchall()
        return [
            ConversationTurn(model_side, str(row["submission"]), str(row["reply"]),
                             datetime.fromisoformat(str(row["created_at"])), int(row["id"]))
            for row in rows
        ]

    def count(self, side: ModelSide | str | None = None) -> int:
        with closing(self._connect()) as connection:
            if side is None:
                row = connection.execute("SELECT COUNT(*) AS n FROM conversation_turns").fetchone()
            else:
                row = connection.execute("SELECT COUNT(*) AS n FROM conversation_turns WHERE side = ?",
                                         (ModelSide.from_value(side).value,)).fetchone()
        return int(row["n"]) if row is not None else 0

    def clear_side(self, side: ModelSide | str) -> int:
        """Delete all conversation turns for one side; return rows removed."""
        model_side = ModelSide.from_value(side)
        with closing(self._connect()) as connection, connection:
            cursor = connection.execute(
                "DELETE FROM conversation_turns WHERE side = ?",
                (model_side.value,),
            )
            return int(cursor.rowcount or 0)

    def close(self) -> None:
        return None
