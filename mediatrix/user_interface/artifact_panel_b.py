"""Model B's editable artifact panel and side-specific History control."""

from __future__ import annotations

from html import escape

from mediatrix.domain.generation_status import GenerationStatus, get_generation_status
from mediatrix.domain.model_side import ModelSide
from mediatrix.domain.working_artifact import WorkingArtifact
from mediatrix.user_interface.generating_indicator import GeneratingIndicator
from mediatrix.user_interface.history_modal import HistoryModal
from mediatrix.user_interface.last_sent_label import LastSentLabel
from mediatrix.user_interface.raw_stream_view import RawStreamView


class ArtifactPanelB:
    """Editable Right panel for LLM B.

    Maintains independent local text, exposes the current edit for Send to A,
    and ignores delayed save responses that would replace newer edits.
    """

    def __init__(
        self,
        *,
        text: str = "",
        revision: int = 0,
        status: GenerationStatus | None = None,
    ) -> None:
        self.side = ModelSide.B
        self._artifact = WorkingArtifact(
            side=ModelSide.B,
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
        """Return the panel's current edited value (source for Send to A)."""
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
        """Expose the current edited Right panel value for Send to A."""
        return self._artifact.for_opposite_send()

    def render(self, artifact_text: str | None = None) -> str:
        """Render the editable panel with History above and Last-sent below."""
        status = self.status
        if artifact_text is not None:
            text = artifact_text
        elif self.revision > 0 or self.current_text:
            text = self.current_text
        else:
            text = status.panel_text
        indicator = GeneratingIndicator(self.side, status=status).render()
        raw = RawStreamView(self.side, status=status).render()
        last_sent = LastSentLabel(self.side).render()
        history_modal = HistoryModal(self.side).render()
        return f"""
<section class="artifact-panel" data-side="b">
  <div class="d-flex justify-content-between align-items-center mb-2">
    <label class="form-label mb-0" for="artifact-b">LLM B</label>
    <button type="button" class="btn btn-sm btn-outline-secondary"
            data-bs-toggle="modal" data-bs-target="#history-modal-b"
            data-history-open="b">History</button>
  </div>
  {indicator}
  <textarea class="form-control artifact-text" id="artifact-b"
            data-side="b" data-revision="{self.revision}"
            data-saved-revision="{self.revision}" rows="12">{escape(text)}</textarea>
  {last_sent}
  {raw}
  {history_modal}
</section>
"""
