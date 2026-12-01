"""Editable working text for one model side."""

from __future__ import annotations

from dataclasses import dataclass

from mediatrix.domain.model_side import ModelSide


@dataclass
class WorkingArtifact:
    """The editable text for one model side, source for the next opposite Send."""

    side: ModelSide
    text: str

    def __post_init__(self) -> None:
        self.side = ModelSide.from_value(self.side)
        if not isinstance(self.text, str):
            raise ValueError("working artifact text must be a string")

    @classmethod
    def from_text(cls, side: ModelSide | str, text: str) -> WorkingArtifact:
        """Build an artifact from a side identifier and current panel text."""
        return cls(side=ModelSide.from_value(side), text=text)
