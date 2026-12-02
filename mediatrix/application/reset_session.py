"""Start a fresh conversation session for one model side."""

from __future__ import annotations

from mediatrix.application._send_support import get_history_store, get_session_store
from mediatrix.domain.generation_status import get_generation_status
from mediatrix.domain.model_side import ModelSide
from mediatrix.infrastructure.history_store import HistoryStore
from mediatrix.infrastructure.session_store import SessionStore


def reset_session(
    side: ModelSide | str,
    *,
    history_store: HistoryStore | None = None,
    session_store: SessionStore | None = None,
) -> dict[str, object]:
    """Wipe prior turns and vendor continuity for one side.

    Built-In / HTTP: next Send uses only the standing system prompt (no history).
    Vendor / Cursor: also clears the stored CLI resume/chat id so the next Send
    creates a fresh continuity session.
    """
    model_side = ModelSide.from_value(side)
    active_history = history_store if history_store is not None else get_history_store()
    active_session = session_store if session_store is not None else get_session_store()
    get_generation_status(model_side).reset_session_state()
    cleared_turns = active_history.clear_side(model_side)
    active_session.clear_vendor_session_id(model_side)
    return {
        "side": model_side.value,
        "cleared_turns": cleared_turns,
        "vendor_session_cleared": True,
    }
