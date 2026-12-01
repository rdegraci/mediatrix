"""Generation-in-progress indicator for a target model side."""

from __future__ import annotations

from html import escape

from mediatrix.domain.generation_status import GenerationStatus, get_generation_status
from mediatrix.domain.model_side import ModelSide


class GeneratingIndicator:
    """Show a target-side spinner or “Generating…” while a reply is in progress.

    Under the final-result-only default the previous artifact remains visible;
    this indicator is secondary feedback and does not rewrite panel content.
    """

    def __init__(
        self,
        side: ModelSide | str,
        *,
        status: GenerationStatus | None = None,
    ) -> None:
        self.side = ModelSide.from_value(side)
        self._status = status

    @property
    def status(self) -> GenerationStatus:
        if self._status is not None:
            return self._status
        return get_generation_status(self.side)

    @property
    def visible(self) -> bool:
        return self.status.show_indicator

    def render(self) -> str:
        """Render Bootstrap spinner markup, hidden when not generating."""
        side_key = escape(self.side.value)
        if not self.visible:
            return (
                f'<div class="generating-indicator d-none" '
                f'data-side="{side_key}" aria-hidden="true"></div>'
            )
        return (
            f'<div class="generating-indicator d-flex align-items-center gap-2" '
            f'data-side="{side_key}" role="status" aria-live="polite">\n'
            f'  <div class="spinner-border spinner-border-sm" aria-hidden="true"></div>\n'
            f'  <span>Generating…</span>\n'
            f"</div>"
        )
