"""Per-side generation lifecycle for explicit Send coordination."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from threading import Lock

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

    Under the final-result-only default, the prior artifact remains visible
    during generation. Only a successful completion supplies a replacement
    reply. Failure clears the generating state without promoting a reply.
    """

    side: ModelSide
    phase: GenerationPhase = GenerationPhase.IDLE
    prior_artifact: str = ""
    final_reply: str | None = None
    error: str | None = None

    @property
    def is_generating(self) -> bool:
        return self.phase is GenerationPhase.GENERATING

    def try_begin(self, prior_artifact: str = "") -> bool:
        """Start generation if idle for this side; reject overlapping Sends."""
        if self.phase is GenerationPhase.GENERATING:
            return False
        self.phase = GenerationPhase.GENERATING
        self.prior_artifact = prior_artifact
        self.final_reply = None
        self.error = None
        return True

    def complete(self, final_reply: str) -> None:
        """Record success; caller may replace the target working artifact."""
        self.phase = GenerationPhase.COMPLETED
        self.final_reply = final_reply
        self.error = None

    def fail(self, message: str) -> None:
        """Clear generating state after failure without a completed reply."""
        self.phase = GenerationPhase.FAILED
        self.final_reply = None
        self.error = message

    def clear(self) -> None:
        """Return to idle after a finished attempt has been observed."""
        self.phase = GenerationPhase.IDLE
        self.final_reply = None
        self.error = None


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
    side: ModelSide | str, *, prior_artifact: str = ""
) -> GenerationStatus:
    """Mark a side as generating or raise if an overlapping Send is active."""
    model_side = ModelSide.from_value(side)
    with _lock:
        status = _statuses[model_side]
        if not status.try_begin(prior_artifact):
            raise DuplicateSubmissionError(
                f"Model {model_side.value.upper()} is already generating"
            )
        return status


def reset_generation_statuses() -> None:
    """Reset both sides to idle (test helper)."""
    with _lock:
        for side in (ModelSide.A, ModelSide.B):
            _statuses[side] = GenerationStatus(side=side)
