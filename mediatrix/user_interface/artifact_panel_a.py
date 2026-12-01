"""Model A artifact panel with editable local text for Send to B."""

from __future__ import annotations

from html import escape

from mediatrix.domain.generation_status import GenerationStatus, get_generation_status
from mediatrix.domain.model_side import ModelSide
from mediatrix.domain.working_artifact import WorkingArtifact
from mediatrix.user_interface.generating_indicator import GeneratingIndicator
from mediatrix.user_interface.raw_stream_view import RawStreamView


class ArtifactPanelA:
    """Editable Left panel for LLM A.

    Maintains independent local text, exposes the current edit for Send to B,
    and ignores delayed save responses that would replace newer edits.
    """

    def __init__(
        self,
        *,
        text: str = "",
        revision: int = 0,
        status: GenerationStatus | None = None,
    ) -> None:
        self.side = ModelSide.A
        self._artifact = WorkingArtifact(
            side=ModelSide.A,
            text=text,
            revision=revision,
        )
        self._status = status

    @property
    def status(self) -> GenerationStatus:
        if self._status is not None:
            return self._status
        return get_generation_status(self.side)

    @property
    def current_text(self) -> str:
        """Return the panel's current edited value (source for Send to B)."""
        return self._artifact.text

    @property
    def revision(self) -> int:
        return self._artifact.revision

    @property
    def artifact(self) -> WorkingArtifact:
        return self._artifact

    def edit(self, text: str) -> WorkingArtifact:
        """Apply a local edit without persisting or sending."""
        self._artifact = self._artifact.with_edit(text)
        return self._artifact

    def apply_save_response(
        self,
        text: str,
        *,
        revision: int,
    ) -> bool:
        """Apply a save response only when it is not older than local edits.

        Returns True when the response was accepted; False when ignored so a
        delayed ACK cannot replace newer panel content.
        """
        previous = self._artifact
        updated = previous.apply_save_response(text, response_revision=revision)
        self._artifact = updated
        return updated is not previous

    def source_for_opposite_send(self) -> WorkingArtifact:
        """Expose the current edited Left panel value for Send to B."""
        return self._artifact.for_opposite_send()

    def render(self, artifact_text: str | None = None) -> str:
        """Render the editable panel with generating indicator and raw stream."""
        status = self.status
        if artifact_text is not None:
            text = artifact_text
        elif self.revision > 0 or self.current_text:
            text = self.current_text
        else:
            text = status.panel_text
        indicator = GeneratingIndicator(self.side, status=status).render()
        raw = RawStreamView(self.side, status=status).render()
        return (
            f'<section class="artifact-panel" data-side="a">\n'
            f'  <label class="form-label" for="artifact-a">LLM A</label>\n'
            f"  {indicator}\n"
            f'  <textarea class="form-control artifact-text" id="artifact-a" '
            f'data-side="a" data-revision="{self.revision}" '
            f'data-saved-revision="{self.revision}" '
            f'rows="12">{escape(text)}</textarea>\n'
            f"  {raw}\n"
            f"</section>"
        )
