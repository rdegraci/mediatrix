"""Per-side generation state for working-panel updates."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from threading import Lock
from typing import Any

from mediatrix.domain.model_role import ResponseDisplayPreference
from mediatrix.domain.model_side import ModelSide


class GenerationPhase(str, Enum):
    """Lifecycle of a target-side generation attempt."""

    IDLE = "idle"
    GENERATING = "generating"
    COMPLETED = "completed"
    FAILED = "failed"


class DuplicateSubmissionError(RuntimeError):
    """Raised when a Send targets a side that is already generating."""


@dataclass
class GenerationStatus:
    """Track generation for one target side.

    Under the final-result-only default, the prior artifact stays visible
    while generating. Only a successful completion replaces it. An incomplete
    or failed stream keeps the prior artifact. The live-stream display
    preference may preview answer text during generation, but never promotes
    reasoning or tool chatter into the working panel.
    """

    side: ModelSide
    phase: GenerationPhase = GenerationPhase.IDLE
    prior_artifact: str = ""
    final_reply: str | None = None
    answer_preview: str = ""
    error: str | None = None
    response_display: ResponseDisplayPreference = (
        ResponseDisplayPreference.FINAL_RESULT_ONLY
    )
    raw_stream_visible: bool = False
    raw_events: tuple[dict[str, Any], ...] = field(default_factory=tuple)

    def start(
        self,
        prior_artifact: str,
        *,
        response_display: ResponseDisplayPreference | str | None = None,
    ) -> None:
        """Begin generation while retaining the prior working artifact."""
        self.phase = GenerationPhase.GENERATING
        self.prior_artifact = prior_artifact
        self.final_reply = None
        self.answer_preview = ""
        self.error = None
        self.raw_events = ()
        if response_display is not None:
            if isinstance(response_display, ResponseDisplayPreference):
                self.response_display = response_display
            else:
                self.response_display = ResponseDisplayPreference(
                    str(response_display).strip().lower()
                )

    def try_begin(
        self,
        prior_artifact: str = "",
        *,
        response_display: ResponseDisplayPreference | str | None = None,
    ) -> bool:
        """Start generation if not already generating; reject overlaps."""
        if self.phase is GenerationPhase.GENERATING:
            return False
        self.start(prior_artifact, response_display=response_display)
        return True

    def update_progress(
        self,
        *,
        answer_preview: str,
        raw_events: tuple[dict[str, Any], ...] = (),
    ) -> None:
        """Update answer preview and raw events during an active generation."""
        if self.phase is not GenerationPhase.GENERATING:
            return
        self.answer_preview = answer_preview
        self.raw_events = raw_events

    def complete(self, final_reply: str) -> None:
        """Record a successful final reply that may replace the panel."""
        self.phase = GenerationPhase.COMPLETED
        self.final_reply = final_reply
        self.answer_preview = final_reply
        self.error = None

    def fail(self, message: str) -> None:
        """Record failure without replacing the prior artifact."""
        self.phase = GenerationPhase.FAILED
        self.final_reply = None
        self.error = message

    def set_raw_stream_visible(self, visible: bool) -> None:
        """Expand or collapse the raw stream inspector for this side."""
        self.raw_stream_visible = bool(visible)

    @property
    def is_generating(self) -> bool:
        return self.phase is GenerationPhase.GENERATING

    @property
    def show_indicator(self) -> bool:
        """Whether the Generating… indicator should be visible."""
        return self.phase is GenerationPhase.GENERATING

    @property
    def panel_text(self) -> str:
        """Text the working panel should display for this side.

        Final-result-only keeps the prior artifact during generation.
        Live-stream may preview answer chunks only — never reasoning/tool text
        (callers must supply answer-only preview text).
        """
        if self.phase is GenerationPhase.GENERATING:
            if (
                self.response_display
                is ResponseDisplayPreference.LIVE_STREAM
                and self.answer_preview
            ):
                return self.answer_preview
            return self.prior_artifact
        if self.phase is GenerationPhase.COMPLETED and self.final_reply is not None:
            return self.final_reply
        return self.prior_artifact

    def to_mapping(self) -> dict[str, object]:
        """Serialize status for UI/API consumers."""
        return {
            "side": self.side.value,
            "phase": self.phase.value,
            "prior_artifact": self.prior_artifact,
            "final_reply": self.final_reply,
            "answer_preview": self.answer_preview,
            "error": self.error,
            "response_display": self.response_display.value,
            "raw_stream_visible": self.raw_stream_visible,
            "is_generating": self.is_generating,
            "show_indicator": self.show_indicator,
            "panel_text": self.panel_text,
            "raw_event_count": len(self.raw_events),
        }


_lock = Lock()
_statuses: dict[ModelSide, GenerationStatus] = {
    ModelSide.A: GenerationStatus(side=ModelSide.A),
    ModelSide.B: GenerationStatus(side=ModelSide.B),
}


def get_generation_status(side: ModelSide | str) -> GenerationStatus:
    """Return the independent generation status for a model side."""
    model_side = ModelSide.from_value(side)
    with _lock:
        return _statuses[model_side]


def begin_generation(
    side: ModelSide | str,
    *,
    prior_artifact: str = "",
    response_display: ResponseDisplayPreference | str | None = None,
) -> GenerationStatus:
    """Mark a side as generating or raise if an overlapping Send is active."""
    model_side = ModelSide.from_value(side)
    with _lock:
        status = _statuses[model_side]
        if not status.try_begin(
            prior_artifact, response_display=response_display
        ):
            raise DuplicateSubmissionError(
                f"Model {model_side.value.upper()} is already generating"
            )
        return status


def reset_generation_statuses() -> None:
    """Reset both sides to idle (test helper)."""
    with _lock:
        for side in (ModelSide.A, ModelSide.B):
            _statuses[side] = GenerationStatus(side=side)
