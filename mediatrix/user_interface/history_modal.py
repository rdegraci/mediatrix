"""History modal with stable message selections and explicit restore."""

from __future__ import annotations

from html import escape
from typing import Sequence

from mediatrix.application.load_history import load_history
from mediatrix.application.restore_artifact_from_history import restore_artifact_from_history
from mediatrix.domain.conversation_turn import ConversationTurn, HistoryMessage, flatten_history_messages
from mediatrix.domain.history_selection import HistorySelection
from mediatrix.domain.model_side import ModelSide
from mediatrix.domain.working_artifact import WorkingArtifact
from mediatrix.infrastructure.artifact_store import ArtifactStore
from mediatrix.infrastructure.history_store import HistoryStore


class HistoryModal:
    def __init__(self, side: ModelSide | str, *, history_store: HistoryStore | None = None,
                 artifact_store: ArtifactStore | None = None) -> None:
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
        self._turns = load_history(self.side, store=self._history_store)
        self._open = True
        return list(self._turns)

    def close(self) -> None:
        self._open = False

    def set_selection(self, start_id: str, end_id: str | None = None) -> HistorySelection:
        selection = HistorySelection(self.side, start_id, start_id if end_id is None else end_id)
        turns = self._turns or load_history(self.side, store=self._history_store)
        selection.resolve_messages(turns, expected_side=self.side)
        self._turns = list(turns)
        self._selection = selection
        return selection

    def clear_selection(self) -> None:
        self._selection = None

    def confirm_restore(self) -> WorkingArtifact:
        if self._selection is None:
            raise ValueError("no history selection to restore")
        return restore_artifact_from_history(
            self.side, self._selection, history_store=self._history_store,
            artifact_store=self._artifact_store,
        )

    def render(self, turns: Sequence[ConversationTurn] | None = None) -> str:
        key = self.side.value
        messages = flatten_history_messages(turns or ()) if all(turn.id is not None for turn in turns or ()) else []
        body = "\n".join(self._render_message(message) for message in messages)
        if not body:
            note = "Open History to load messages." if turns is None else "No history yet."
            body = f'<div class="list-group-item text-secondary">{note}</div>'
        return f"""
<div class="modal fade" id="{self.modal_id}" tabindex="-1"
     aria-labelledby="{self.modal_id}-label" aria-hidden="true" data-history-side="{key}">
  <div class="modal-dialog modal-lg modal-dialog-scrollable">
    <div class="modal-content">
      <div class="modal-header">
        <h2 class="modal-title fs-5" id="{self.modal_id}-label">LLM {key.upper()} History</h2>
        <button type="button" class="btn-close" data-bs-dismiss="modal" aria-label="Close"></button>
      </div>
      <div class="modal-body">
        <p class="small text-secondary">Select one message or a contiguous range. Only Restore selection changes the working panel; it never sends to a model.</p>
        <div class="history-log list-group" data-history-log="{key}">{body}</div>
        <p data-history-error role="status" class="text-danger"></p>
      </div>
      <div class="modal-footer">
        <button type="button" class="btn btn-outline-secondary" data-bs-dismiss="modal">Cancel</button>
        <button type="button" class="btn btn-primary" data-history-restore="{key}">Restore selection</button>
      </div>
    </div>
  </div>
</div>
"""

    @staticmethod
    def _render_message(message: HistoryMessage) -> str:
        label = "Submission" if message.kind == "submission" else "Reply"
        message_id = escape(message.id)
        return (
            '<label class="list-group-item list-group-item-action">'
            f'<input class="form-check-input me-2" type="checkbox" data-history-message-id="{message_id}" value="{message_id}">'
            f'<span class="fw-semibold">{label}</span>'
            f'<div class="small text-secondary">{escape(message.created_at.isoformat())}</div>'
            f'<pre class="mb-0 small mt-1">{escape(message.text)}</pre></label>'
        )
