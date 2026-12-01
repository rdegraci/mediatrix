"""Record and retrieve timestamps for explicit Send submissions."""

from __future__ import annotations

from datetime import datetime, timezone

from mediatrix.application._send_support import get_session_store
from mediatrix.domain.model_side import ModelSide
from mediatrix.infrastructure.session_store import SessionStore


def load_last_sent(
    side: ModelSide | str, *, store: SessionStore | None = None,
) -> datetime | None:
    """Return the persisted last-sent timestamp for the selected side."""
    active = store if store is not None else get_session_store()
    return active.get_last_sent(ModelSide.from_value(side))


def record_last_sent(
    side: ModelSide | str, sent_at: datetime, *, store: SessionStore | None = None,
) -> None:
    """Record the send timestamp for the selected side on submission."""
    model_side = ModelSide.from_value(side)
    if not isinstance(sent_at, datetime):
        raise ValueError("sent_at must be a datetime")
    if sent_at.tzinfo is None:
        sent_at = sent_at.replace(tzinfo=timezone.utc)
    active = store if store is not None else get_session_store()
    active.set_last_sent(model_side, sent_at)
