"""Generation-in-progress indicator for a target model side."""

from __future__ import annotations

from html import escape

from mediatrix.domain.generation_status import GenerationStatus, get_generation_status
from mediatrix.domain.model_side import ModelSide


class GeneratingIndicator:
    """Show a spinner beside the side title while a reply is in progress.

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
        """Render an inline Bootstrap spinner, hidden when not generating."""
        side_key = escape(self.side.value)
        hidden_class = " d-none" if not self.visible else ""
        aria_hidden = "true" if not self.visible else "false"
        live = (
            ' role="status" aria-live="polite"'
            if self.visible
            else ""
        )
        # Keep spinner markup in the DOM so client toggles do not rebuild it.
        return (
            f'<span class="generating-indicator{hidden_class}" '
            f'data-side="{side_key}" aria-hidden="{aria_hidden}"{live}>'
            f'<span class="spinner-border spinner-border-sm" aria-hidden="true">'
            f"</span>"
            f'<span class="visually-hidden">Generating…</span>'
            f"</span>"
        )
