"""Per-side generation lifecycle and working-panel display state."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from threading import RLock
from typing import Any

from mediatrix.domain.model_role import ResponseDisplayPreference
from mediatrix.domain.model_side import ModelSide


class GenerationPhase(str, Enum):
    IDLE = "idle"
    GENERATING = "generating"
    COMPLETED = "completed"
    FAILED = "failed"


class DuplicateSubmissionError(RuntimeError):
    """Raised when a Send targets a side that is already generating."""


# Protect transitions and snapshots; never hold this lock during model I/O.
_lock = RLock()


@dataclass
class GenerationStatus:
    side: ModelSide
    phase: GenerationPhase = GenerationPhase.IDLE
    prior_artifact: str = ""
    final_reply: str | None = None
    answer_preview: str = ""
    error: str | None = None
    response_display: ResponseDisplayPreference = ResponseDisplayPreference.FINAL_RESULT_ONLY
    raw_stream_visible: bool = False
    raw_events: tuple[dict[str, Any], ...] = field(default_factory=tuple)

    def start(
        self, prior_artifact: str, *,
        response_display: ResponseDisplayPreference | str | None = None,
    ) -> None:
        if isinstance(response_display, str) and not isinstance(response_display, ResponseDisplayPreference):
            response_display = ResponseDisplayPreference(response_display.strip().lower())
        with _lock:
            if response_display is not None:
                self.response_display = response_display
            self.prior_artifact = prior_artifact
            self.final_reply = None
            self.answer_preview = ""
            self.error = None
            self.raw_events = ()
            self.phase = GenerationPhase.GENERATING

    def try_begin(
        self, prior_artifact: str = "", *,
        response_display: ResponseDisplayPreference | str | None = None,
    ) -> bool:
        with _lock:
            if self.is_generating:
                return False
            self.start(prior_artifact, response_display=response_display)
            return True

    def update_progress(
        self, *, answer_preview: str, raw_events: tuple[dict[str, Any], ...] = (),
    ) -> None:
        with _lock:
            if self.is_generating:
                self.answer_preview = answer_preview
                self.raw_events = raw_events

    def complete(self, final_reply: str) -> None:
        with _lock:
            self.final_reply = final_reply
            self.answer_preview = final_reply
            self.error = None
            self.phase = GenerationPhase.COMPLETED

    def fail(self, message: str) -> None:
        with _lock:
            # Do not promote a partial preview into the working panel.
            self.final_reply = None
            self.answer_preview = ""
            self.error = message
            self.phase = GenerationPhase.FAILED

    def clear(self) -> None:
        with _lock:
            if not self.is_generating:
                self.final_reply = None
                self.answer_preview = ""
                self.error = None
                self.phase = GenerationPhase.IDLE

    def reset_session_state(self) -> None:
        """Clear reply/raw stream state for a new conversation session."""
        with _lock:
            if self.is_generating:
                raise RuntimeError(
                    f"Cannot reset session while {self.side.value} is generating"
                )
            self.final_reply = None
            self.answer_preview = ""
            self.error = None
            self.raw_events = ()
            self.phase = GenerationPhase.IDLE

    def set_raw_stream_visible(self, visible: bool) -> None:
        with _lock:
            self.raw_stream_visible = bool(visible)

    @property
    def is_generating(self) -> bool:
        with _lock:
            return self.phase is GenerationPhase.GENERATING

    @property
    def show_indicator(self) -> bool:
        return self.is_generating

    @property
    def panel_text(self) -> str:
        with _lock:
            if self.is_generating and self.response_display is ResponseDisplayPreference.LIVE_STREAM:
                return self.answer_preview or self.prior_artifact
            if self.phase is GenerationPhase.COMPLETED and self.final_reply is not None:
                return self.final_reply
            return self.prior_artifact

    def to_mapping(self) -> dict[str, object]:
        with _lock:
            return {
                "side": self.side.value, "phase": self.phase.value,
                "prior_artifact": self.prior_artifact, "final_reply": self.final_reply,
                "answer_preview": self.answer_preview, "error": self.error,
                "response_display": self.response_display.value,
                "raw_stream_visible": self.raw_stream_visible,
                "is_generating": self.is_generating, "show_indicator": self.show_indicator,
                "panel_text": self.panel_text, "raw_event_count": len(self.raw_events),
            }


_statuses = {side: GenerationStatus(side=side) for side in (ModelSide.A, ModelSide.B)}


def get_generation_status(side: ModelSide | str) -> GenerationStatus:
    with _lock:
        return _statuses[ModelSide.from_value(side)]


def begin_generation(
    side: ModelSide | str, *, prior_artifact: str = "",
    response_display: ResponseDisplayPreference | str | None = None,
) -> GenerationStatus:
    model_side = ModelSide.from_value(side)
    with _lock:
        status = _statuses[model_side]
        if not status.try_begin(prior_artifact, response_display=response_display):
            raise DuplicateSubmissionError(f"Model {model_side.value.upper()} is already generating")
        return status


def reset_generation_statuses() -> None:
    """Reset both sides to idle (test helper)."""
    with _lock:
        for side in (ModelSide.A, ModelSide.B):
            _statuses[side] = GenerationStatus(side=side)
