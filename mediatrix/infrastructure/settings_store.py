"""Local persistence for per-side model settings."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any, Mapping

from mediatrix.domain.llm_provider import LlmProvider
from mediatrix.domain.model_side import ModelSide

_SCHEMA = """
CREATE TABLE IF NOT EXISTS side_settings (
    side TEXT PRIMARY KEY CHECK (side IN ('a', 'b')),
    role_label TEXT NOT NULL,
    description TEXT NOT NULL,
    system_prompt TEXT NOT NULL,
    provider TEXT NOT NULL DEFAULT 'openai',
    model TEXT NOT NULL,
    cwd TEXT NOT NULL DEFAULT '',
    harness TEXT NOT NULL DEFAULT 'none',
    write_files INTEGER NOT NULL DEFAULT 0 CHECK (write_files IN (0, 1)),
    run_commands INTEGER NOT NULL DEFAULT 0 CHECK (run_commands IN (0, 1)),
    generation_parameters TEXT NOT NULL,
    has_source_code_access INTEGER NOT NULL CHECK (has_source_code_access IN (0, 1)),
    can_use_tools INTEGER NOT NULL CHECK (can_use_tools IN (0, 1)),
    response_display TEXT NOT NULL
);
"""


class SettingsStore:
    """Represent local storage for persistent model settings."""

    def __init__(self, path: Path | str) -> None:
        self._path = Path(path)
        if self._path.parent and not self._path.parent.exists():
            self._path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    @property
    def path(self) -> Path:
        """Return the SQLite database path."""
        return self._path

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self._path)
        connection.row_factory = sqlite3.Row
        return connection

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.execute(_SCHEMA)
            _ensure_column(
                connection, "provider", "TEXT NOT NULL DEFAULT 'openai'"
            )
            _ensure_column(connection, "cwd", "TEXT NOT NULL DEFAULT ''")
            harness_added = _ensure_column(
                connection, "harness", "TEXT NOT NULL DEFAULT 'none'"
            )
            # Pre-harness rows used can_use_tools alone; map checked tools → Built-In.
            if harness_added:
                connection.execute(
                    """
                    UPDATE side_settings
                    SET harness = 'built_in'
                    WHERE can_use_tools = 1 AND harness = 'none'
                    """
                )
            write_files_added = _ensure_column(
                connection,
                "write_files",
                "INTEGER NOT NULL DEFAULT 0 CHECK (write_files IN (0, 1))",
            )
            # Product default: LLM B may write files.
            if write_files_added:
                connection.execute(
                    "UPDATE side_settings SET write_files = 1 WHERE side = 'b'"
                )
            run_commands_added = _ensure_column(
                connection,
                "run_commands",
                "INTEGER NOT NULL DEFAULT 0 CHECK (run_commands IN (0, 1))",
            )
            # Product default: LLM B may run allowlisted commands.
            if run_commands_added:
                connection.execute(
                    "UPDATE side_settings SET run_commands = 1 WHERE side = 'b'"
                )
            connection.commit()

    def get(self, side: ModelSide) -> dict[str, Any] | None:
        """Return persisted settings for a side, or None if unset."""
        side_key = ModelSide.from_value(side).value
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT role_label, description, system_prompt, provider, model,
                       cwd, harness, write_files, run_commands,
                       generation_parameters, has_source_code_access,
                       can_use_tools, response_display
                FROM side_settings
                WHERE side = ?
                """,
                (side_key,),
            ).fetchone()
        if row is None:
            return None
        return _row_to_mapping(row)

    def put(self, side: ModelSide, settings: Mapping[str, Any]) -> None:
        """Persist the full settings payload for one side."""
        side_key = ModelSide.from_value(side).value
        payload = dict(settings)
        generation_parameters = payload.get("generation_parameters", {})
        flags = payload.get("capability_flags", {})
        provider = str(payload.get("provider", LlmProvider.OPENAI.value))
        cwd = str(payload.get("cwd", "") or "")
        harness = str(payload.get("harness", "none") or "none")
        write_files = 1 if payload.get("write_files") else 0
        run_commands = 1 if payload.get("run_commands") else 0
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO side_settings (
                    side, role_label, description, system_prompt, provider, model,
                    cwd, harness, write_files, run_commands, generation_parameters,
                    has_source_code_access, can_use_tools, response_display
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(side) DO UPDATE SET
                    role_label = excluded.role_label,
                    description = excluded.description,
                    system_prompt = excluded.system_prompt,
                    provider = excluded.provider,
                    model = excluded.model,
                    cwd = excluded.cwd,
                    harness = excluded.harness,
                    write_files = excluded.write_files,
                    run_commands = excluded.run_commands,
                    generation_parameters = excluded.generation_parameters,
                    has_source_code_access = excluded.has_source_code_access,
                    can_use_tools = excluded.can_use_tools,
                    response_display = excluded.response_display
                """,
                (
                    side_key,
                    str(payload["role_label"]),
                    str(payload["description"]),
                    str(payload["system_prompt"]),
                    provider,
                    str(payload["model"]),
                    cwd,
                    harness,
                    write_files,
                    run_commands,
                    # allow_nan=False rejects NaN/infinity that are not JSON-safe.
                    json.dumps(
                        generation_parameters, sort_keys=True, allow_nan=False
                    ),
                    1 if flags.get("has_source_code_access") else 0,
                    1 if flags.get("can_use_tools") else 0,
                    str(payload["response_display"]),
                ),
            )
            connection.commit()

    def delete(self, side: ModelSide) -> None:
        """Remove persisted settings for one side only."""
        side_key = ModelSide.from_value(side).value
        with self._connect() as connection:
            connection.execute(
                "DELETE FROM side_settings WHERE side = ?",
                (side_key,),
            )
            connection.commit()

    def close(self) -> None:
        """No persistent connection is held; provided for reopen tests."""
        return None


def _ensure_column(
    connection: sqlite3.Connection, name: str, declaration: str
) -> bool:
    columns = {
        str(row[1])
        for row in connection.execute("PRAGMA table_info(side_settings)")
    }
    if name in columns:
        return False
    connection.execute(
        f"ALTER TABLE side_settings ADD COLUMN {name} {declaration}"
    )
    return True


def _row_to_mapping(row: sqlite3.Row) -> dict[str, Any]:
    keys = set(row.keys())
    provider = row["provider"] if "provider" in keys else LlmProvider.OPENAI.value
    cwd = row["cwd"] if "cwd" in keys else ""
    harness = row["harness"] if "harness" in keys else "none"
    write_files = bool(row["write_files"]) if "write_files" in keys else False
    run_commands = bool(row["run_commands"]) if "run_commands" in keys else False
    return {
        "role_label": row["role_label"],
        "description": row["description"],
        "system_prompt": row["system_prompt"],
        "provider": str(provider or LlmProvider.OPENAI.value),
        "model": row["model"],
        "cwd": str(cwd or ""),
        "harness": str(harness or "none"),
        "write_files": write_files,
        "run_commands": run_commands,
        "generation_parameters": json.loads(row["generation_parameters"]),
        "capability_flags": {
            "has_source_code_access": bool(row["has_source_code_access"]),
            "can_use_tools": bool(row["can_use_tools"]),
        },
        "response_display": row["response_display"],
    }
