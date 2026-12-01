"""Shared execution path for explicit Send to A and Send to B."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

from mediatrix.application._send_support import (
    Clock,
    ModelCaller,
    SettingsLoader,
    build_prepared_request,
    composed_submission_text,
    get_artifact_store,
    get_history_store,
    get_model_caller,
    get_session_store,
    resolve_settings_loader,
    utc_now,
    validate_source_for_direction,
)
from mediatrix.application.record_last_sent import record_last_sent
from mediatrix.domain.compose_mode import ComposeMode
from mediatrix.domain.conversation_turn import ConversationTurn
from mediatrix.domain.generation_status import begin_generation
from mediatrix.domain.mediation_message import MediationMessage
from mediatrix.domain.send_direction import SendDirection
from mediatrix.domain.working_artifact import WorkingArtifact
from mediatrix.infrastructure.artifact_store import ArtifactStore
from mediatrix.infrastructure.history_store import HistoryStore
from mediatrix.infrastructure.session_store import SessionStore
from mediatrix.infrastructure.settings_store import SettingsStore

logger = logging.getLogger(__name__)


async def execute_send(
    direction: SendDirection,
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
    clock: Clock | None = None,
) -> WorkingArtifact:
    """Run one explicit Send for the given direction."""
    if not isinstance(source, WorkingArtifact):
        raise TypeError("source must be a WorkingArtifact")
    validate_source_for_direction(direction, source)

    target = direction.target
    active_history = history_store if history_store is not None else get_history_store()
    active_artifacts = (
        artifact_store if artifact_store is not None else get_artifact_store()
    )
    active_session = session_store if session_store is not None else get_session_store()
    load_settings = resolve_settings_loader(settings_loader, settings_store)
    caller = model_caller if model_caller is not None else get_model_caller()
    now = clock if clock is not None else utc_now

    prior_target = active_artifacts.get(target) or ""
    status = begin_generation(target, prior_artifact=prior_target)

    submitted_at = now()
    record_last_sent(target, submitted_at, store=active_session)

    try:
        # Fresh settings at submission time — do not reuse a stale snapshot.
        settings: Mapping[str, Any] = dict(load_settings(target))
        # Only the target side's conversation context is included.
        history = active_history.list_turns(target)
        composed = composed_submission_text(source, message, mode)
        prepared = build_prepared_request(
            settings=settings,
            source=source,
            message=message,
            mode=mode,
            history=history,
        )
        reply = await caller(prepared)
        if not isinstance(reply, str):
            raise TypeError("model caller must return a string reply")

        completed = ConversationTurn(
            side=target,
            submission=composed,
            reply=reply,
            created_at=submitted_at,
        )
        active_history.append(completed)
        active_artifacts.put(target, reply)
        status.complete(reply)
        logger.info(
            "Send %s completed for side=%s reply_chars=%s",
            direction.value,
            target.value,
            len(reply),
        )
        return WorkingArtifact(side=target, text=reply)
    except Exception as exc:
        status.fail(str(exc) or type(exc).__name__)
        logger.exception(
            "Send %s failed for side=%s; prior artifact retained",
            direction.value,
            target.value,
        )
        raise
