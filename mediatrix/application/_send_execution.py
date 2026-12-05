"""Shared execution path for explicit Send to A and Send to B."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping, Sequence
from typing import Any

from mediatrix.application._send_support import (
    Clock,
    ModelCaller,
    SettingsLoader,
    get_artifact_store,
    get_history_store,
    get_model_caller,
    get_session_store,
    resolve_settings_loader,
    utc_now,
    validate_source_for_direction,
)
from mediatrix.application._workspace_support import StreamCaller, require_model_transport
from mediatrix.application.buffer_final_result import buffer_final_result
from mediatrix.application.compose_payload import compose_payload, compose_user_text
from mediatrix.application.record_last_sent import record_last_sent
from mediatrix.application.run_harness_turn import run_harness_turn
from mediatrix.application.run_vendor_turn import run_vendor_turn
from mediatrix.domain.compose_mode import ComposeMode
from mediatrix.domain.conversation_turn import ConversationTurn
from mediatrix.domain.generation_status import begin_generation
from mediatrix.domain.mediation_message import MediationMessage
from mediatrix.domain.model_role import ResponseDisplayPreference
from mediatrix.domain.send_direction import SendDirection
from mediatrix.domain.working_artifact import WorkingArtifact
from mediatrix.infrastructure.artifact_store import ArtifactStore
from mediatrix.infrastructure.built_in_harness import harness_enabled
from mediatrix.infrastructure.history_store import HistoryStore
from mediatrix.infrastructure.session_store import SessionStore
from mediatrix.infrastructure.settings_store import SettingsStore
from mediatrix.infrastructure.stream_buffer import StreamBuffer, StreamEvent
from mediatrix.infrastructure.vendor_cli import vendor_harness_enabled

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
    stream_caller: StreamCaller | None = None,
    clock: Clock | None = None,
) -> WorkingArtifact:
    """Submit the current editor snapshot and persist only a completed answer."""
    if not isinstance(source, WorkingArtifact):
        raise TypeError("source must be a WorkingArtifact")
    validate_source_for_direction(direction, source)
    target = direction.target
    active_history = history_store if history_store is not None else get_history_store()
    active_artifacts = artifact_store if artifact_store is not None else get_artifact_store()
    active_session = session_store if session_store is not None else get_session_store()
    load_settings = resolve_settings_loader(settings_loader, settings_store)
    now = clock if clock is not None else utc_now
    prior = active_artifacts.get_artifact(target)
    settings: Mapping[str, Any] = dict(load_settings(target))
    display = settings.get(
        "response_display", ResponseDisplayPreference.FINAL_RESULT_ONLY.value
    )
    status = begin_generation(
        target, prior_artifact=prior.text if prior is not None else "", response_display=display
    )

    try:
        history = active_history.list_turns(target)
        composed = compose_user_text(source, message, mode)
        submitted_at = now()
        record_last_sent(target, submitted_at, store=active_session)

        # Prefer an explicitly injected caller (tests / custom wiring) over harness.
        explicit_transport = model_caller is not None or stream_caller is not None
        # These turns block on a process or HTTP call. A thread lets the
        # event loop keep serving the other pane and progress polls.
        if vendor_harness_enabled(settings) and not explicit_transport:
            reply, harness_events = await asyncio.to_thread(
                run_vendor_turn,
                side=target,
                settings=settings,
                history=history,
                composed_user_text=composed,
                session_store=active_session,
            )
            buffer_final_result(
                harness_events, buffer=StreamBuffer(), side=target
            )
        elif harness_enabled(settings) and not explicit_transport:
            reply, harness_events = await asyncio.to_thread(
                run_harness_turn,
                settings=settings,
                history=history,
                composed_user_text=composed,
            )
            buffer_final_result(
                harness_events, buffer=StreamBuffer(), side=target
            )
        else:
            if model_caller is None and stream_caller is None:
                try:
                    model_caller, stream_caller = require_model_transport()
                except RuntimeError:
                    from mediatrix.infrastructure.provider_clients import (
                        provider_stream_caller,
                    )

                    stream_caller = provider_stream_caller(
                        str(settings.get("provider", "openai"))
                    )
            prepared = compose_payload(
                source,
                message,
                mode,
                target_settings=settings,
                history=history,
                stream=stream_caller is not None,
            )
            if stream_caller is not None:
                events = await stream_caller(prepared)
                reply = buffer_final_result(
                    list(events), buffer=StreamBuffer(), side=target
                )
            else:
                if model_caller is None:
                    raise RuntimeError("No model caller configured")
                reply = await model_caller(prepared)
        if not isinstance(reply, str):
            raise TypeError("model caller must return a string reply")

        active_history.append(ConversationTurn(
            side=target, submission=composed, reply=reply, created_at=submitted_at,
        ))
        result = active_artifacts.put(
            target, reply, revision=(prior.revision + 1 if prior is not None else 0)
        )
        status.complete(reply)
        logger.info("Send %s completed for side=%s", direction.value, target.value)
        return result
    except Exception as exc:
        status.fail(str(exc) or type(exc).__name__)
        logger.exception("Send %s failed for side=%s", direction.value, target.value)
        raise
    finally:
        if status.is_generating:
            status.fail("Generation interrupted")


def stream_events_from_text_chunks(chunks: Sequence[str]) -> list[StreamEvent]:
    """Build a controlled answer stream for tests."""
    return [*(StreamEvent.answer(chunk) for chunk in chunks), StreamEvent.done()]
