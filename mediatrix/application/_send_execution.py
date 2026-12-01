"""Shared execution path for explicit Send to A and Send to B."""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from typing import Any

from mediatrix.application._workspace_support import (
    Clock,
    ModelCaller,
    SettingsLoader,
    StreamCaller,
    build_prepared_request,
    compose_user_text,
    get_artifact_store,
    get_history_store,
    get_session_store,
    require_model_transport,
    resolve_settings_loader,
    utc_now,
    validate_source_for_direction,
)
from mediatrix.application.buffer_final_result import buffer_final_result
from mediatrix.application.record_last_sent import record_last_sent
from mediatrix.domain.compose_mode import ComposeMode
from mediatrix.domain.conversation_turn import ConversationTurn
from mediatrix.domain.generation_status import begin_generation
from mediatrix.domain.mediation_message import MediationMessage
from mediatrix.domain.model_role import ResponseDisplayPreference
from mediatrix.domain.send_direction import SendDirection
from mediatrix.domain.working_artifact import WorkingArtifact
from mediatrix.infrastructure.artifact_store import ArtifactStore
from mediatrix.infrastructure.history_store import HistoryStore
from mediatrix.infrastructure.openai_compatible import PreparedChatRequest
from mediatrix.infrastructure.session_store import SessionStore
from mediatrix.infrastructure.settings_store import SettingsStore
from mediatrix.infrastructure.stream_buffer import StreamBuffer, StreamEvent

logger = logging.getLogger("mediatrix.send")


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
    stream_caller: StreamCaller | None = None,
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
    now = clock if clock is not None else utc_now

    if model_caller is None and stream_caller is None:
        model_caller, stream_caller = require_model_transport()

    prior_target = active_artifacts.get(target) or ""
    # Fresh settings at submission time — do not reuse a stale snapshot.
    settings: Mapping[str, Any] = dict(load_settings(target))
    display = settings.get(
        "response_display", ResponseDisplayPreference.FINAL_RESULT_ONLY.value
    )
    status = begin_generation(
        target,
        prior_artifact=prior_target,
        response_display=str(display),
    )

    submitted_at = now()
    record_last_sent(target, submitted_at, store=active_session)

    try:
        history = active_history.list_turns(target)
        composed = compose_user_text(source, message, mode)
        use_stream = stream_caller is not None
        prepared = build_prepared_request(
            settings=settings,
            composed_user_text=composed,
            history=history,
            stream=use_stream,
        )
        reply = await _invoke_model(
            prepared,
            status_side=target,
            model_caller=model_caller,
            stream_caller=stream_caller,
        )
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
        if status.is_generating:
            status.fail(str(exc) or type(exc).__name__)
        logger.exception(
            "Send %s failed for side=%s; prior artifact retained",
            direction.value,
            target.value,
        )
        raise


async def _invoke_model(
    prepared: PreparedChatRequest,
    *,
    status_side: Any,
    model_caller: ModelCaller | None,
    stream_caller: StreamCaller | None,
) -> str:
    """Prefer a controlled stream when configured; otherwise complete."""
    if stream_caller is not None:
        events: Sequence[Any] = await stream_caller(prepared)
        return buffer_final_result(
            events if isinstance(events, Sequence) else list(events),
            buffer=StreamBuffer(),
            side=status_side,
        )
    if model_caller is None:
        raise RuntimeError("No model caller configured")
    return await model_caller(prepared)


def stream_events_from_text_chunks(chunks: Sequence[str]) -> list[StreamEvent]:
    """Helper for tests: answer chunks followed by a done event."""
    events = [StreamEvent.answer(chunk) for chunk in chunks]
    events.append(StreamEvent.done())
    return events
