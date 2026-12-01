"""Retrieve the selected side's ordered conversation log."""

from __future__ import annotations

from mediatrix.application._send_support import get_history_store
from mediatrix.domain.conversation_turn import ConversationTurn
from mediatrix.domain.model_side import ModelSide
from mediatrix.infrastructure.history_store import HistoryStore


def load_history(
    side: ModelSide | str,
    *,
    store: HistoryStore | None = None,
) -> list[ConversationTurn]:
    """Load the full ordered conversation history for the selected side."""
    model_side = ModelSide.from_value(side)
    active = store if store is not None else get_history_store()
    return active.list_turns(model_side)
