"""Collect streamed model events and expose the completed answer separately."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import Enum
from typing import Any


class StreamEventKind(str, Enum):
    """Classify stream events for answer assembly vs raw inspection."""

    ANSWER = "answer"
    REASONING = "reasoning"
    TOOL = "tool"
    RAW = "raw"
    DONE = "done"
    ERROR = "error"


@dataclass(frozen=True)
class StreamEvent:
    """One normalized stream event from a model response."""

    kind: StreamEventKind
    text: str = ""
    raw: str = ""

    @classmethod
    def answer(cls, text: str, *, raw: str = "") -> StreamEvent:
        return cls(kind=StreamEventKind.ANSWER, text=text, raw=raw or text)

    @classmethod
    def reasoning(cls, text: str, *, raw: str = "") -> StreamEvent:
        return cls(kind=StreamEventKind.REASONING, text=text, raw=raw or text)

    @classmethod
    def tool(cls, text: str, *, raw: str = "") -> StreamEvent:
        return cls(kind=StreamEventKind.TOOL, text=text, raw=raw or text)

    @classmethod
    def raw_event(cls, raw: str, *, text: str = "") -> StreamEvent:
        return cls(kind=StreamEventKind.RAW, text=text, raw=raw)

    @classmethod
    def done(cls, *, raw: str = "[DONE]") -> StreamEvent:
        return cls(kind=StreamEventKind.DONE, raw=raw)

    @classmethod
    def error(cls, message: str, *, raw: str = "") -> StreamEvent:
        return cls(kind=StreamEventKind.ERROR, text=message, raw=raw or message)

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> StreamEvent:
        """Build an event from a mapping used by tests and adapters."""
        kind_raw = data.get("kind", data.get("type", StreamEventKind.RAW.value))
        if isinstance(kind_raw, StreamEventKind):
            kind = kind_raw
        else:
            kind = StreamEventKind(str(kind_raw).strip().lower())
        text = str(data.get("text", data.get("content", data.get("content_delta", ""))))
        raw = str(data.get("raw", data.get("raw_event", text)))
        return cls(kind=kind, text=text, raw=raw)


def normalize_stream_event(event: StreamEvent | Mapping[str, Any] | str) -> StreamEvent:
    """Normalize heterogeneous event inputs into a StreamEvent."""
    if isinstance(event, StreamEvent):
        return event
    if isinstance(event, str):
        return StreamEvent.answer(event)
    if isinstance(event, Mapping):
        return StreamEvent.from_mapping(event)
    raise TypeError(f"Unsupported stream event type: {type(event)!r}")


class StreamBufferError(Exception):
    """Raised when a buffered stream fails or ends without completion."""

    def __init__(self, message: str, *, incomplete: bool = False) -> None:
        super().__init__(message)
        self.incomplete = incomplete


class StreamBuffer:
    """Collect response events and expose the completed answer separately.

    Answer text is assembled only from ANSWER events. Reasoning, tool, and
    other non-answer events are retained for the raw stream inspector and
    never contribute to the completed model message.
    """

    def __init__(self) -> None:
        self._answer_parts: list[str] = []
        self._raw_events: list[StreamEvent] = []
        self._completed = False
        self._failed = False
        self._error: str | None = None

    def ingest(self, event: StreamEvent | Mapping[str, Any] | str) -> None:
        """Accept one event. No-ops after completion or failure."""
        if self._completed or self._failed:
            return

        normalized = normalize_stream_event(event)
        self._raw_events.append(normalized)

        if normalized.kind is StreamEventKind.ANSWER:
            if normalized.text:
                self._answer_parts.append(normalized.text)
            return

        if normalized.kind is StreamEventKind.DONE:
            self._completed = True
            return

        if normalized.kind is StreamEventKind.ERROR:
            self._failed = True
            self._error = normalized.text or "Stream failed."
            return

        # Reasoning, tool, and opaque raw events stay out of the answer.

    def ingest_many(
        self, events: Iterable[StreamEvent | Mapping[str, Any] | str]
    ) -> None:
        """Ingest a sequence of events in order."""
        for event in events:
            self.ingest(event)
            if self._failed or self._completed:
                return

    def mark_complete(self) -> None:
        """Mark the stream successfully finished if not already failed."""
        if self._failed:
            return
        self._completed = True

    def mark_failed(self, message: str) -> None:
        """Mark the stream failed without promoting a partial answer."""
        if self._completed:
            return
        self._failed = True
        self._error = message
        self._raw_events.append(StreamEvent.error(message))

    @property
    def answer_preview(self) -> str:
        """Accumulated answer text so far (excludes reasoning and tool chatter)."""
        return "".join(self._answer_parts)

    @property
    def final_message(self) -> str | None:
        """Completed answer text, or None until a successful completion."""
        if not self._completed or self._failed:
            return None
        return self.answer_preview

    @property
    def raw_events(self) -> tuple[StreamEvent, ...]:
        """All ingested events for the secondary raw stream view."""
        return tuple(self._raw_events)

    @property
    def is_complete(self) -> bool:
        return self._completed and not self._failed

    @property
    def is_failed(self) -> bool:
        return self._failed

    @property
    def error(self) -> str | None:
        return self._error

    def require_final_message(self) -> str:
        """Return the completed answer or raise if incomplete/failed."""
        if self._failed:
            raise StreamBufferError(self._error or "Stream failed.")
        if not self._completed:
            raise StreamBufferError(
                "Stream ended before completion.",
                incomplete=True,
            )
        return self.answer_preview
