"""Last-sent timestamp stub."""

from datetime import datetime

from mediatrix.domain.model_side import ModelSide


def record_last_sent(side: ModelSide, sent_at: datetime) -> None:
    """Record the send timestamp for the selected side."""
    raise NotImplementedError
