"""Editable working text for one model side."""

from __future__ import annotations

from dataclasses import dataclass

from mediatrix.domain.model_side import ModelSide


@dataclass(frozen=True)
class WorkingArtifact:
    """The editable text for one model side, source for the next opposite Send.

    Blank and multiline text are preserved exactly. ``revision`` tracks local
    edits so a delayed save response cannot replace newer panel content.
    """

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
    def from_text(
        cls,
        side: ModelSide | str,
        text: str,
        *,
        revision: int = 0,
    ) -> WorkingArtifact:
        """Build an artifact from a side identifier and current panel text."""
        return cls(side=ModelSide.from_value(side), text=text, revision=revision)

    def with_edit(self, text: str) -> WorkingArtifact:
        """Return a new artifact for a local edit, bumping the revision."""
        if not isinstance(text, str):
            raise ValueError("working artifact text must be a string")
        return WorkingArtifact(
            side=self.side,
            text=text,
            revision=self.revision + 1,
        )

    def apply_save_response(
        self,
        text: str,
        *,
        response_revision: int,
    ) -> WorkingArtifact:
        """Apply a save ACK only when it is not older than the current edit.

        Delayed responses for a prior revision leave newer local edits intact.
        """
        if not isinstance(text, str):
            raise ValueError("working artifact text must be a string")
        if not isinstance(response_revision, int) or isinstance(
            response_revision, bool
        ):
            raise ValueError("response_revision must be an int")
        if response_revision < self.revision:
            return self
        return WorkingArtifact(
            side=self.side,
            text=text,
            revision=response_revision,
        )

    def for_opposite_send(self) -> WorkingArtifact:
        """Expose the current edited value as the source for a Send."""
        return WorkingArtifact(
            side=self.side,
            text=self.text,
            revision=self.revision,
        )
