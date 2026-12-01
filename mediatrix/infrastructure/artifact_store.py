"""Persist editable working artifacts independently of conversation history."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from mediatrix.domain.model_side import ModelSide
from mediatrix.domain.working_artifact import WorkingArtifact

_SCHEMA = """
CREATE TABLE IF NOT EXISTS working_artifacts (
    side TEXT PRIMARY KEY CHECK (side IN ('a', 'b')),
    text TEXT NOT NULL,
    revision INTEGER NOT NULL DEFAULT 0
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
            columns = {
                str(row["name"])
                for row in connection.execute("PRAGMA table_info(working_artifacts)")
            }
            if "revision" not in columns:
                connection.execute(
                    "ALTER TABLE working_artifacts "
                    "ADD COLUMN revision INTEGER NOT NULL DEFAULT 0"
                )
            connection.commit()

    def get(self, side: ModelSide | str) -> str | None:
        """Return the persisted working text for a side, or None if unset."""
        artifact = self.get_artifact(side)
        if artifact is None:
            return None
        return artifact.text

    def get_artifact(self, side: ModelSide | str) -> WorkingArtifact | None:
        """Return the persisted artifact (exact text + revision), or None."""
        side_key = ModelSide.from_value(side).value
        with self._connect() as connection:
            row = connection.execute(
                "SELECT text, revision FROM working_artifacts WHERE side = ?",
                (side_key,),
            ).fetchone()
        if row is None:
            return None
        return WorkingArtifact(
            side=ModelSide.from_value(side_key),
            text=str(row["text"]),
            revision=int(row["revision"]),
        )

    def put(
        self,
        side: ModelSide | str,
        text: str,
        *,
        revision: int = 0,
    ) -> WorkingArtifact:
        """Replace the working artifact for one side only.

        Blank strings and embedded newlines are stored exactly as provided.
        """
        if not isinstance(text, str):
            raise ValueError("artifact text must be a string")
        if not isinstance(revision, int) or isinstance(revision, bool):
            raise ValueError("revision must be an int")
        if revision < 0:
            raise ValueError("revision must be >= 0")
        model_side = ModelSide.from_value(side)
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO working_artifacts (side, text, revision) VALUES (?, ?, ?)
                ON CONFLICT(side) DO UPDATE SET
                    text = excluded.text,
                    revision = excluded.revision
                """,
                (model_side.value, text, revision),
            )
            connection.commit()
        return WorkingArtifact(side=model_side, text=text, revision=revision)

    def close(self) -> None:
        return None
