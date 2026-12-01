"""History browser modal with explicit restore confirmation."""

from __future__ import annotations

from html import escape
from typing import Sequence

from mediatrix.application.load_history import load_history
from mediatrix.application.restore_artifact_from_history import (
    restore_artifact_from_history,
)
from mediatrix.domain.conversation_turn import (
    ConversationTurn,
    HistoryMessage,
    flatten_history_messages,
)
from mediatrix.domain.history_selection import HistorySelection
from mediatrix.domain.model_side import ModelSide
from mediatrix.domain.working_artifact import WorkingArtifact
from mediatrix.infrastructure.artifact_store import ArtifactStore
from mediatrix.infrastructure.history_store import HistoryStore


class HistoryModal:
    """Show the full scrollable log and restore only on explicit confirmation.

    Opening the modal or changing the selection leaves the working panel
    untouched. Only ``confirm_restore`` copies text into the panel artifact.
    """

    def __init__(
        self,
        side: ModelSide | str,
        *,
        history_store: HistoryStore | None = None,
        artifact_store: ArtifactStore | None = None,
    ) -> None:
        self.side = ModelSide.from_value(side)
        self._history_store = history_store
        self._artifact_store = artifact_store
        self._turns: list[ConversationTurn] = []
        self._selection: HistorySelection | None = None
        self._open = False

    @property
    def modal_id(self) -> str:
        return f"history-modal-{self.side.value}"

    @property
    def is_open(self) -> bool:
        return self._open

    @property
    def selection(self) -> HistorySelection | None:
        return self._selection

    def open(self) -> list[ConversationTurn]:
        """Open the modal and load history without touching the working panel."""
        self._open = True
        self._turns = load_history(self.side, store=self._history_store)
        return list(self._turns)

    def close(self) -> None:
        """Close the modal without restoring or mutating history."""
        self._open = False

    def set_selection(
        self,
        start_id: str,
        end_id: str | None = None,
    ) -> HistorySelection:
        """Update the current selection without restoring into the panel."""
        selection = HistorySelection(
            side=self.side,
            start_id=start_id,
            end_id=start_id if end_id is None else end_id,
        )
        # Validate against the currently loaded (or freshly loaded) log.
        turns = self._turns or load_history(self.side, store=self._history_store)
        selection.resolve_messages(turns, expected_side=self.side)
        self._turns = list(turns)
        self._selection = selection
        return selection

    def clear_selection(self) -> None:
        """Clear the selection without touching the working panel."""
        self._selection = None

    def confirm_restore(self) -> WorkingArtifact:
        """Persist the current selection into this side's working artifact."""
        if self._selection is None:
            raise ValueError("no history selection to restore")
        return restore_artifact_from_history(
            self.side,
            self._selection,
            history_store=self._history_store,
            artifact_store=self._artifact_store,
        )

    def render(
        self,
        turns: Sequence[ConversationTurn] | None = None,
    ) -> str:
        """Render Bootstrap modal shell with stable message selection ids."""
        side_key = escape(self.side.value)
        title = "LLM A History" if self.side is ModelSide.A else "LLM B History"
        body = self._render_messages(turns)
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
          Opening or changing selection never overwrites the panel.
          Restore never sends to a model.
        </p>
        <div class="history-log list-group overflow-auto"
             style="max-height: 24rem"
             data-history-log="{side_key}">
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

    def _render_messages(
        self,
        turns: Sequence[ConversationTurn] | None,
    ) -> str:
        if turns is None:
            return (
                '<div class="list-group-item text-secondary">'
                "Open History to load messages.</div>"
            )
        try:
            messages = flatten_history_messages(turns)
        except ValueError:
            messages = []
        if not messages:
            return (
                '<div class="list-group-item text-secondary">'
                "No history yet.</div>"
            )
        return "\n".join(self._render_message(message) for message in messages)

    def _render_message(self, message: HistoryMessage) -> str:
        label = "Submission" if message.kind == "submission" else "Reply"
        message_id = escape(message.id)
        return (
            '<label class="list-group-item list-group-item-action">'
            f'<input class="form-check-input me-2" type="checkbox" '
            f'data-history-message-id="{message_id}" value="{message_id}">'
            f'<span class="fw-semibold">{escape(label)}</span>'
            f'<div class="small text-secondary">'
            f"{escape(message.created_at.isoformat())}</div>"
            f'<pre class="mb-0 small mt-1">{escape(message.text)}</pre>'
            "</label>"
        )
