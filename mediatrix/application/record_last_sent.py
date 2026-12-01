"""Record and retrieve when an explicit Send was submitted to a target side."""

from __future__ import annotations

from datetime import datetime, timezone

from mediatrix.application._workspace_support import get_session_store
from mediatrix.domain.model_side import ModelSide
from mediatrix.infrastructure.session_store import SessionStore


def load_last_sent(
    side: ModelSide | str,
    *,
    store: SessionStore | None = None,
) -> datetime | None:
    """Return the persisted last-sent timestamp for the selected side."""
    model_side = ModelSide.from_value(side)
    active_store = store if store is not None else get_session_store()
    return active_store.get_last_sent(model_side)


def record_last_sent(
    side: ModelSide | str,
    sent_at: datetime,
    *,
    store: SessionStore | None = None,
) -> None:
    """Record the send timestamp for the selected side on submission."""
    model_side = ModelSide.from_value(side)
    if not isinstance(sent_at, datetime):
        raise ValueError("sent_at must be a datetime")
    if sent_at.tzinfo is None:
        sent_at = sent_at.replace(tzinfo=timezone.utc)
    active_store = store if store is not None else get_session_store()
    active_store.set_last_sent(model_side, sent_at)
