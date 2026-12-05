"""Model B's editable artifact panel and side-specific controls."""

from __future__ import annotations

from html import escape

from mediatrix.domain.generation_status import GenerationStatus, get_generation_status
from mediatrix.domain.model_side import ModelSide
from mediatrix.domain.working_artifact import WorkingArtifact
from mediatrix.infrastructure.session_store import SessionStore
from mediatrix.user_interface.direct_message_box import DirectMessageBox
from mediatrix.user_interface.generating_indicator import GeneratingIndicator
from mediatrix.user_interface.history_modal import HistoryModal
from mediatrix.user_interface.last_sent_label import LastSentLabel
from mediatrix.user_interface.raw_stream_view import RawStreamView


class ArtifactPanelB:
    """Editable Right panel; its current text is the source for Send to A."""

    def __init__(self, *, text: str = "", revision: int = 0,
                 status: GenerationStatus | None = None) -> None:
        self.side = ModelSide.B
        self._artifact = WorkingArtifact(self.side, text, revision)
        self._status = status

    @property
    def status(self) -> GenerationStatus:
        return self._status if self._status is not None else get_generation_status(self.side)

    @property
    def current_text(self) -> str:
        return self._artifact.text

    @property
    def revision(self) -> int:
        return self._artifact.revision

    @property
    def artifact(self) -> WorkingArtifact:
        return self._artifact

    def edit(self, text: str) -> WorkingArtifact:
        self._artifact = self._artifact.with_edit(text)
        return self._artifact

    def apply_save_response(self, text: str, *, revision: int) -> bool:
        previous = self._artifact
        self._artifact = previous.apply_save_response(text, response_revision=revision)
        return self._artifact is not previous

    def source_for_opposite_send(self) -> WorkingArtifact:
        return self._artifact.for_opposite_send()

    def render(
        self,
        artifact_text: str | None = None,
        *,
        session_store: SessionStore | None = None,
        model: str = "",
    ) -> str:
        status = self.status
        if artifact_text is not None:
            text = artifact_text
        elif status.is_generating:
            text = status.panel_text
        else:
            text = self.current_text
        indicator = GeneratingIndicator(self.side, status=status).render()
        last_sent = LastSentLabel(self.side, store=session_store).render()
        title = escape(self.side.heading(model))
        message = DirectMessageBox(self.side, model=model).render()
        history = HistoryModal(self.side).render()
        return f"""
<section class="artifact-panel" data-side="b">
  <div class="d-flex justify-content-between align-items-center mb-2">
    <div class="d-flex align-items-center gap-2">
      <label class="form-label mb-0" for="artifact-b">{title}</label>
      {indicator}
    </div>
    <button type="button" class="btn btn-sm btn-outline-secondary"
            data-bs-toggle="modal" data-bs-target="#history-modal-b"
            data-history-open="b">History</button>
  </div>
  <textarea class="form-control artifact-text" id="artifact-b" data-side="b"
            data-revision="{self.revision}" data-saved-revision="{self.revision}" rows="12">
{escape(text)}</textarea>
  {last_sent}
  {message}
  {history}
</section>
"""

    def render_stream(self) -> str:
        return RawStreamView(self.side, status=self.status).render()
