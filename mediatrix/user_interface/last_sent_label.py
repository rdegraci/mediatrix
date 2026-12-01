"""Last-sent timestamp display beneath an artifact panel."""

from __future__ import annotations

from datetime import datetime, timezone

from mediatrix.application.record_last_sent import load_last_sent
from mediatrix.domain.model_side import ModelSide
from mediatrix.infrastructure.session_store import SessionStore


class LastSentLabel:
    def __init__(self, side: ModelSide | str, *, store: SessionStore | None = None) -> None:
        self.side = ModelSide.from_value(side)
        self._store = store

    def sent_at(self) -> datetime | None:
        return load_last_sent(self.side, store=self._store)

    def format(self, sent_at: datetime | None = None, *, relative: bool = False,
               now: datetime | None = None) -> str:
        value = sent_at if sent_at is not None else self.sent_at()
        if value is None:
            return "Last sent: never"
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        if not relative:
            return f"Last sent: {value.isoformat()}"
        reference = now if now is not None else datetime.now(timezone.utc)
        if reference.tzinfo is None:
            reference = reference.replace(tzinfo=timezone.utc)
        seconds = max(0, int((reference - value).total_seconds()))
        if seconds < 60:
            return f"Last sent: {seconds}s ago"
        if seconds < 3600:
            return f"Last sent: {seconds // 60}m ago"
        if seconds < 48 * 3600:
            return f"Last sent: {seconds // 3600}h ago"
        return f"Last sent: {seconds // 86400}d ago"

    def render(self, *, relative: bool = False) -> str:
        return (
            f'<div class="last-sent-label text-secondary small mt-1" data-side="{self.side.value}" '
            f'data-relative="{str(relative).lower()}">{self.format(relative=relative)}</div>'
        )
