"""Persist editable working artifacts independently of conversation history."""

from __future__ import annotations

import sqlite3
from contextlib import closing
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
    def __init__(self, path: Path | str) -> None:
        self._path = Path(path)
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
        with closing(self._connect()) as connection, connection:
            connection.execute(_SCHEMA)
            columns = {row["name"] for row in connection.execute("PRAGMA table_info(working_artifacts)")}
            if "revision" not in columns:
                connection.execute("ALTER TABLE working_artifacts ADD COLUMN revision INTEGER NOT NULL DEFAULT 0")

    def get(self, side: ModelSide | str) -> str | None:
        artifact = self.get_artifact(side)
        return artifact.text if artifact is not None else None

    def get_artifact(self, side: ModelSide | str) -> WorkingArtifact | None:
        model_side = ModelSide.from_value(side)
        with closing(self._connect()) as connection:
            row = connection.execute(
                "SELECT text, revision FROM working_artifacts WHERE side = ?", (model_side.value,),
            ).fetchone()
        if row is None:
            return None
        return WorkingArtifact(model_side, str(row["text"]), int(row["revision"]))

    def put(self, side: ModelSide | str, text: str, *, revision: int = 0) -> WorkingArtifact:
        artifact = WorkingArtifact.from_text(side, text, revision=revision)
        with closing(self._connect()) as connection, connection:
            connection.execute(
                """
                INSERT INTO working_artifacts (side, text, revision) VALUES (?, ?, ?)
                ON CONFLICT(side) DO UPDATE SET
                    text = excluded.text,
                    revision = excluded.revision
                WHERE excluded.revision >= working_artifacts.revision
                """,
                (artifact.side.value, artifact.text, artifact.revision),
            )
            row = connection.execute(
                "SELECT text, revision FROM working_artifacts WHERE side = ?",
                (artifact.side.value,),
            ).fetchone()
        if row is None:
            return artifact
        return WorkingArtifact(artifact.side, str(row["text"]), int(row["revision"]))

    def close(self) -> None:
        return None
