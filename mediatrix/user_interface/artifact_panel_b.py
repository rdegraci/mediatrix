"""Model B artifact panel with History above and generation chrome."""

from __future__ import annotations

from html import escape

from mediatrix.domain.generation_status import GenerationStatus, get_generation_status
from mediatrix.domain.model_side import ModelSide
from mediatrix.user_interface.generating_indicator import GeneratingIndicator
from mediatrix.user_interface.history_modal import HistoryModal
from mediatrix.user_interface.last_sent_label import LastSentLabel
from mediatrix.user_interface.raw_stream_view import RawStreamView


class ArtifactPanelB:
    """Represent the right editable working artifact panel for LLM B."""

    def __init__(self, *, status: GenerationStatus | None = None) -> None:
        self.side = ModelSide.B
        self._status = status

    @property
    def status(self) -> GenerationStatus:
        if self._status is not None:
            return self._status
        return get_generation_status(self.side)

    def render(self, artifact_text: str | None = None) -> str:
        """Render the editable panel with History above and Last-sent below."""
        status = self.status
        text = status.panel_text if artifact_text is None else artifact_text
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
            data-side="b" rows="12">{escape(text)}</textarea>
  {last_sent}
  {raw}
  {history_modal}
</section>
"""
