"""Persist editable working artifacts independently of conversation history."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from mediatrix.domain.model_side import ModelSide

_SCHEMA = """
CREATE TABLE IF NOT EXISTS working_artifacts (
    side TEXT PRIMARY KEY CHECK (side IN ('a', 'b')),
    text TEXT NOT NULL
);
"""


class ArtifactStore:
    """Persist and retrieve the current working artifact for each side."""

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
            connection.execute(_SCHEMA)
            connection.commit()

    def get(self, side: ModelSide | str) -> str | None:
        """Return the persisted working text for a side, or None if unset."""
        side_key = ModelSide.from_value(side).value
        with self._connect() as connection:
            row = connection.execute(
                "SELECT text FROM working_artifacts WHERE side = ?",
                (side_key,),
            ).fetchone()
        if row is None:
            return None
        return str(row["text"])

    def put(self, side: ModelSide | str, text: str) -> None:
        """Replace the working artifact for one side only."""
        if not isinstance(text, str):
            raise ValueError("artifact text must be a string")
        side_key = ModelSide.from_value(side).value
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO working_artifacts (side, text) VALUES (?, ?)
                ON CONFLICT(side) DO UPDATE SET text = excluded.text
                """,
                (side_key, text),
            )
            connection.commit()

    def close(self) -> None:
        return None
