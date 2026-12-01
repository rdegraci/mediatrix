"""Explicit Send to A: Right panel → LLM A."""

from __future__ import annotations

from mediatrix.application._send_execution import execute_send
from mediatrix.application._workspace_support import (
    Clock,
    ModelCaller,
    SettingsLoader,
    StreamCaller,
)
from mediatrix.domain.compose_mode import ComposeMode
from mediatrix.domain.mediation_message import MediationMessage
from mediatrix.domain.send_direction import SendDirection
from mediatrix.domain.working_artifact import WorkingArtifact
from mediatrix.infrastructure.artifact_store import ArtifactStore
from mediatrix.infrastructure.history_store import HistoryStore
from mediatrix.infrastructure.session_store import SessionStore
from mediatrix.infrastructure.settings_store import SettingsStore


async def send_to_a(
    source: WorkingArtifact,
    message: MediationMessage | str,
    mode: ComposeMode | str,
    *,
    settings_loader: SettingsLoader | None = None,
    settings_store: SettingsStore | None = None,
    history_store: HistoryStore | None = None,
    artifact_store: ArtifactStore | None = None,
    session_store: SessionStore | None = None,
    model_caller: ModelCaller | None = None,
    stream_caller: StreamCaller | None = None,
    clock: Clock | None = None,
) -> WorkingArtifact:
    """Send B's current edited artifact and one-off instructions to model A.

    Captures ``source`` text even when that edit has not yet been persisted.
    Loads fresh A settings and only A's conversation context. Records
    Last-sent on submission. On success, replaces only A's artifact and
    appends A's completed turn. On failure, clears generating state without
    replacing the prior artifact or recording a completed turn.
    """
    return await execute_send(
        SendDirection.TO_A,
        source,
        message,
        mode,
        settings_loader=settings_loader,
        settings_store=settings_store,
        history_store=history_store,
        artifact_store=artifact_store,
        session_store=session_store,
        model_caller=model_caller,
        stream_caller=stream_caller,
        clock=clock,
    )
