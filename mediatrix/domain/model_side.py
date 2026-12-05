"""Model side identity for the two primary workspace panes."""

from __future__ import annotations

from enum import Enum


class ModelSide(str, Enum):
    """Identify LLM A (left) or LLM B (right)."""

    A = "a"
    B = "b"

    @classmethod
    def from_value(cls, value: object) -> ModelSide:
        """Parse a side from a string or enum value."""
        if isinstance(value, ModelSide):
            return value
        if isinstance(value, str):
            normalized = value.strip().lower()
            try:
                return cls(normalized)
            except ValueError as exc:
                raise ValueError(
                    f"Invalid model side {value!r}; expected 'a' or 'b'"
                ) from exc
        raise ValueError(f"Invalid model side {value!r}; expected 'a' or 'b'")

    @property
    def opposite(self) -> ModelSide:
        """Return the other primary side (A ↔ B)."""
        return ModelSide.B if self is ModelSide.A else ModelSide.A

    def heading(self, model: object = "") -> str:
        """Side title, with the configured model when one is set."""
        base = "LLM A" if self is ModelSide.A else "LLM B"
        text = model.strip() if isinstance(model, str) else ""
        if not text:
            return base
        return f"{base}: {text}"
