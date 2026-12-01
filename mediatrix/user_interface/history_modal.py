"""History browser modal with explicit restore confirmation."""

from __future__ import annotations

from html import escape
from typing import Sequence

from mediatrix.domain.conversation_turn import ConversationTurn
from mediatrix.domain.model_side import ModelSide


class HistoryModal:
    """Show the full scrollable log and restore only on explicit confirmation."""

    def __init__(self, side: ModelSide | str) -> None:
        self.side = ModelSide.from_value(side)

    @property
    def modal_id(self) -> str:
        return f"history-modal-{self.side.value}"

    def render(
        self,
        turns: Sequence[ConversationTurn] | None = None,
    ) -> str:
        """Render Bootstrap modal shell; turns may be empty until loaded via API."""
        side_key = escape(self.side.value)
        title = "LLM A History" if self.side is ModelSide.A else "LLM B History"
        body = self._render_turns(turns or ())
        return f"""
<div class="modal fade" id="{self.modal_id}" tabindex="-1"
     aria-labelledby="{self.modal_id}-label" aria-hidden="true"
     data-history-side="{side_key}">
  <div class="modal-dialog modal-lg modal-dialog-scrollable">
    <div class="modal-content">
      <div class="modal-header">
        <h2 class="modal-title fs-5" id="{self.modal_id}-label">{escape(title)}</h2>
        <button type="button" class="btn-close" data-bs-dismiss="modal"
                aria-label="Close"></button>
      </div>
      <div class="modal-body">
        <p class="small text-secondary">
          Select a single message or contiguous range, then restore explicitly.
          Restore never sends to a model.
        </p>
        <div class="history-log list-group" data-history-log="{side_key}">
          {body}
        </div>
      </div>
      <div class="modal-footer">
        <button type="button" class="btn btn-outline-secondary"
                data-bs-dismiss="modal">Cancel</button>
        <button type="button" class="btn btn-primary"
                data-history-restore="{side_key}">
          Restore selection
        </button>
      </div>
    </div>
  </div>
</div>
"""

    def _render_turns(self, turns: Sequence[ConversationTurn]) -> str:
        if not turns:
            return (
                '<div class="list-group-item text-secondary">'
                "No history yet.</div>"
            )
        items: list[str] = []
        for index, turn in enumerate(turns):
            items.append(
                '<label class="list-group-item list-group-item-action">'
                f'<input class="form-check-input me-2" type="checkbox" '
                f'data-history-index="{index}" value="{index}">'
                f'<span class="fw-semibold">Turn {index + 1}</span>'
                f'<div class="small text-secondary">'
                f"{escape(turn.created_at.isoformat())}</div>"
                f'<pre class="mb-0 small mt-1">{escape(turn.reply)}</pre>'
                "</label>"
            )
        return "\n".join(items)
