"""Last-sent timestamp display beneath an artifact panel."""

from __future__ import annotations

from datetime import datetime, timezone

from mediatrix.application._workspace_support import get_session_store
from mediatrix.domain.model_side import ModelSide
from mediatrix.infrastructure.session_store import SessionStore


class LastSentLabel:
    """Display the corresponding side's last-sent timestamp."""

    def __init__(
        self,
        side: ModelSide | str,
        *,
        store: SessionStore | None = None,
    ) -> None:
        self.side = ModelSide.from_value(side)
        self._store = store

    def sent_at(self) -> datetime | None:
        """Load the persisted last-sent timestamp for this side."""
        store = self._store if self._store is not None else get_session_store()
        return store.get_last_sent(self.side)

    def format(
        self,
        sent_at: datetime | None = None,
        *,
        relative: bool = False,
        now: datetime | None = None,
    ) -> str:
        """Format absolute or relative last-sent text for display."""
        value = sent_at if sent_at is not None else self.sent_at()
        if value is None:
            return "Last sent: never"
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        if relative:
            reference = now if now is not None else datetime.now(timezone.utc)
            if reference.tzinfo is None:
                reference = reference.replace(tzinfo=timezone.utc)
            seconds = max(0, int((reference - value).total_seconds()))
            if seconds < 60:
                return f"Last sent: {seconds}s ago"
            minutes = seconds // 60
            if minutes < 60:
                return f"Last sent: {minutes}m ago"
            hours = minutes // 60
            if hours < 48:
                return f"Last sent: {hours}h ago"
            days = hours // 24
            return f"Last sent: {days}d ago"
        return f"Last sent: {value.isoformat()}"

    def render(self, *, relative: bool = False) -> str:
        """Render a label element for the workspace panel."""
        text = self.format(relative=relative)
        return (
            f'<div class="last-sent-label text-secondary small mt-1" '
            f'data-side="{self.side.value}" '
            f'data-relative="{str(relative).lower()}">{text}</div>'
        )
