"""Assemble a completed model message from buffered stream events."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from mediatrix.domain.generation_status import GenerationStatus, get_generation_status
from mediatrix.domain.model_side import ModelSide
from mediatrix.infrastructure.stream_buffer import (
    StreamBuffer,
    StreamBufferError,
    StreamEvent,
    normalize_stream_event,
)


def _event_mapping(event: StreamEvent) -> dict[str, Any]:
    return {"kind": event.kind.value, "text": event.text, "raw": event.raw}


def _sync_status(status: GenerationStatus, buffer: StreamBuffer) -> None:
    status.update_progress(
        answer_preview=buffer.answer_preview,
        raw_events=tuple(_event_mapping(event) for event in buffer.raw_events),
    )
    if buffer.is_failed:
        status.fail(buffer.error or "Stream failed.")
    elif buffer.is_complete:
        final = buffer.final_message
        if final is None:
            status.fail("Completed stream produced no final message.")
        else:
            status.complete(final)


def buffer_final_result(
    events: Iterable[StreamEvent | Mapping[str, Any] | str],
    *,
    buffer: StreamBuffer | None = None,
    status: GenerationStatus | None = None,
    side: ModelSide | str | None = None,
) -> str:
    """Consume events through StreamBuffer and return the completed answer.

    Non-answer events (reasoning, tool chatter, opaque raw) are retained on
    the buffer for the raw stream view and never enter the returned message.
    Incomplete or failed streams raise StreamBufferError and do not yield a
    final reply for the working panel.
    """
    buf = buffer if buffer is not None else StreamBuffer()
    target_status = status
    if target_status is None and side is not None:
        target_status = get_generation_status(side)

    try:
        for event in events:
            normalized = normalize_stream_event(event)
            buf.ingest(normalized)
            if target_status is not None and target_status.is_generating:
                target_status.update_progress(
                    answer_preview=buf.answer_preview,
                    raw_events=tuple(
                        _event_mapping(item) for item in buf.raw_events
                    ),
                )
            if buf.is_failed:
                if target_status is not None:
                    target_status.fail(buf.error or "Stream failed.")
                raise StreamBufferError(buf.error or "Stream failed.")
            if buf.is_complete:
                break
    except Exception as exc:
        # Iterator / transport failures must leave the target failed, not
        # stuck generating with a partial preview still treated as live.
        if target_status is not None and target_status.is_generating:
            target_status.fail(str(exc) or type(exc).__name__)
        raise

    if not buf.is_complete:
        if target_status is not None:
            target_status.fail("Stream ended before completion.")
        raise StreamBufferError(
            "Stream ended before completion.",
            incomplete=True,
        )

    if target_status is not None:
        _sync_status(target_status, buf)

    return buf.require_final_message()
