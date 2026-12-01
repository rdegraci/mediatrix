"""Editable working text for one model side."""

from __future__ import annotations

from dataclasses import dataclass, replace

from mediatrix.domain.model_side import ModelSide


@dataclass(frozen=True)
class WorkingArtifact:
    """An editable snapshot with a revision used to ignore stale save responses."""

    side: ModelSide
    text: str
    revision: int = 0

    def __post_init__(self) -> None:
        object.__setattr__(self, "side", ModelSide.from_value(self.side))
        if not isinstance(self.text, str):
            raise ValueError("working artifact text must be a string")
        if not isinstance(self.revision, int) or isinstance(self.revision, bool):
            raise ValueError("revision must be an int")
        if self.revision < 0:
            raise ValueError("revision must be >= 0")

    @classmethod
    def from_text(cls, side: ModelSide | str, text: str, *, revision: int = 0) -> WorkingArtifact:
        return cls(side=ModelSide.from_value(side), text=text, revision=revision)

    def with_edit(self, text: str) -> WorkingArtifact:
        return replace(self, text=text, revision=self.revision + 1)

    def apply_save_response(self, text: str, *, response_revision: int) -> WorkingArtifact:
        candidate = replace(self, text=text, revision=response_revision)
        return self if response_revision < self.revision else candidate

    def for_opposite_send(self) -> WorkingArtifact:
        """Expose the current edited snapshot for the opposite Send."""
        return replace(self)
