"""Model B artifact panel with generation chrome."""

from __future__ import annotations

from html import escape

from mediatrix.domain.generation_status import GenerationStatus, get_generation_status
from mediatrix.domain.model_side import ModelSide
from mediatrix.user_interface.generating_indicator import GeneratingIndicator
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
        """Render the editable panel with generating indicator and raw stream."""
        status = self.status
        text = status.panel_text if artifact_text is None else artifact_text
        indicator = GeneratingIndicator(self.side, status=status).render()
        raw = RawStreamView(self.side, status=status).render()
        return (
            f'<section class="artifact-panel" data-side="b">\n'
            f'  <label class="form-label" for="artifact-b">LLM B</label>\n'
            f"  {indicator}\n"
            f'  <textarea class="form-control artifact-text" id="artifact-b" '
            f'data-side="b" rows="12">{escape(text)}</textarea>\n'
            f"  {raw}\n"
            f"</section>"
        )
