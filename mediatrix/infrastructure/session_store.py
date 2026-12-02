"""Local persistence for workspace session metadata (last-sent timestamps)."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from mediatrix.domain.model_side import ModelSide

_SCHEMA = """
CREATE TABLE IF NOT EXISTS session_meta (
    side TEXT PRIMARY KEY CHECK (side IN ('a', 'b')),
    last_sent_at TEXT,
    vendor_session_id TEXT
);
"""


class SessionStore:
    """Persist per-side last-sent timestamps and vendor CLI session ids."""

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
                str(row[1])
                for row in connection.execute("PRAGMA table_info(session_meta)")
            }
            if "vendor_session_id" not in columns:
                connection.execute(
                    "ALTER TABLE session_meta ADD COLUMN vendor_session_id TEXT"
                )
            connection.commit()

    def get_last_sent(self, side: ModelSide | str) -> datetime | None:
        """Return the last-sent timestamp for a side, or None if never sent."""
        side_key = ModelSide.from_value(side).value
        with self._connect() as connection:
            row = connection.execute(
                "SELECT last_sent_at FROM session_meta WHERE side = ?",
                (side_key,),
            ).fetchone()
        if row is None or row["last_sent_at"] is None:
            return None
        value = datetime.fromisoformat(str(row["last_sent_at"]))
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value

    def set_last_sent(self, side: ModelSide | str, sent_at: datetime) -> None:
        """Record when an explicit request was submitted to the target side."""
        side_key = ModelSide.from_value(side).value
        if sent_at.tzinfo is None:
            sent_at = sent_at.replace(tzinfo=timezone.utc)
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO session_meta (side, last_sent_at) VALUES (?, ?)
                ON CONFLICT(side) DO UPDATE SET last_sent_at = excluded.last_sent_at
                """,
                (side_key, sent_at.isoformat()),
            )
            connection.commit()

    def get_vendor_session_id(self, side: ModelSide | str) -> str | None:
        """Return the persisted vendor CLI session/chat id for a side."""
        side_key = ModelSide.from_value(side).value
        with self._connect() as connection:
            row = connection.execute(
                "SELECT vendor_session_id FROM session_meta WHERE side = ?",
                (side_key,),
            ).fetchone()
        if row is None or row["vendor_session_id"] is None:
            return None
        value = str(row["vendor_session_id"]).strip()
        return value or None

    def set_vendor_session_id(self, side: ModelSide | str, session_id: str) -> None:
        """Persist the vendor CLI session/chat id for a side."""
        side_key = ModelSide.from_value(side).value
        text = str(session_id).strip()
        if not text:
            raise ValueError("vendor session id must not be empty")
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO session_meta (side, vendor_session_id) VALUES (?, ?)
                ON CONFLICT(side) DO UPDATE SET
                    vendor_session_id = excluded.vendor_session_id
                """,
                (side_key, text),
            )
            connection.commit()

    def clear_vendor_session_id(self, side: ModelSide | str) -> None:
        """Clear the vendor CLI session/chat id for a side."""
        side_key = ModelSide.from_value(side).value
        with self._connect() as connection:
            connection.execute(
                """
                UPDATE session_meta
                SET vendor_session_id = NULL
                WHERE side = ?
                """,
                (side_key,),
            )
            connection.commit()

    def close(self) -> None:
        """No persistent connection is held; provided for reopen tests."""
        return None
