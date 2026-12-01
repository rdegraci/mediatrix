"""Append-only conversation history for LLM A and LLM B."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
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
    """Append and retrieve ordered conversation turns per side."""

    def __init__(self, path: Path | str) -> None:
        self._path = Path(path)
        if self._path.parent and not self._path.parent.exists():
            self._path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    @property
    def path(self) -> Path:
        return self._path

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self._path)
        connection.row_factory = sqlite3.Row
        return connection

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.executescript(_SCHEMA)
            connection.commit()

    def append(self, turn: ConversationTurn) -> ConversationTurn:
        """Append a completed turn and return it with a stable store id."""
        side_key = turn.side.value
        created_at = turn.created_at
        if created_at.tzinfo is None:
            created_at = created_at.replace(tzinfo=timezone.utc)
        with self._connect() as connection:
            cursor = connection.execute(
                """
                INSERT INTO conversation_turns (side, submission, reply, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (side_key, turn.submission, turn.reply, created_at.isoformat()),
            )
            connection.commit()
            raw_id = cursor.lastrowid
            if raw_id is None:
                raise RuntimeError("failed to assign conversation turn id")
            turn_id = int(raw_id)
        return turn.with_id(turn_id)

    def list_turns(self, side: ModelSide | str) -> list[ConversationTurn]:
        """Return the full ordered conversation log for one side only."""
        side_key = ModelSide.from_value(side).value
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT id, side, submission, reply, created_at
                FROM conversation_turns
                WHERE side = ?
                ORDER BY id ASC
                """,
                (side_key,),
            ).fetchall()
        turns: list[ConversationTurn] = []
        for row in rows:
            created = datetime.fromisoformat(str(row["created_at"]))
            if created.tzinfo is None:
                created = created.replace(tzinfo=timezone.utc)
            turns.append(
                ConversationTurn(
                    side=ModelSide.from_value(row["side"]),
                    submission=str(row["submission"]),
                    reply=str(row["reply"]),
                    created_at=created,
                    id=int(row["id"]),
                )
            )
        return turns

    def count(self, side: ModelSide | str | None = None) -> int:
        """Return the number of stored turns, optionally for one side."""
        with self._connect() as connection:
            if side is None:
                row = connection.execute(
                    "SELECT COUNT(*) AS n FROM conversation_turns"
                ).fetchone()
            else:
                side_key = ModelSide.from_value(side).value
                row = connection.execute(
                    "SELECT COUNT(*) AS n FROM conversation_turns WHERE side = ?",
                    (side_key,),
                ).fetchone()
        return int(row["n"]) if row is not None else 0

    def close(self) -> None:
        return None
