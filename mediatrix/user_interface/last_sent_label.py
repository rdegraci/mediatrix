"""Last-sent timestamp display beneath an artifact panel."""

from __future__ import annotations

from datetime import datetime, timezone
from html import escape

from mediatrix.application.record_last_sent import load_last_sent
from mediatrix.domain.model_side import ModelSide
from mediatrix.infrastructure.session_store import SessionStore


def _aware(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


class LastSentLabel:
    def __init__(self, side: ModelSide | str, *, store: SessionStore | None = None) -> None:
        self.side = ModelSide.from_value(side)
        self._store = store

    def sent_at(self) -> datetime | None:
        return load_last_sent(self.side, store=self._store)

    def is_most_recent(self) -> bool:
        """Return True when this side's stamp is the latest of A/B."""
        mine = self.sent_at()
        if mine is None:
            return False
        other_side = ModelSide.B if self.side is ModelSide.A else ModelSide.A
        other = load_last_sent(other_side, store=self._store)
        if other is None:
            return True
        return _aware(mine) >= _aware(other)

    def format(self, sent_at: datetime | None = None, *, relative: bool = False,
               now: datetime | None = None) -> str:
        value = sent_at if sent_at is not None else self.sent_at()
        if value is None:
            return "Last sent: never"
        value = _aware(value)
        if not relative:
            return f"Last sent: {value.isoformat()}"
        reference = now if now is not None else datetime.now(timezone.utc)
        reference = _aware(reference)
        seconds = max(0, int((reference - value).total_seconds()))
        if seconds < 60:
            return f"Last sent: {seconds}s ago"
        if seconds < 3600:
            return f"Last sent: {seconds // 60}m ago"
        if seconds < 48 * 3600:
            return f"Last sent: {seconds // 3600}h ago"
        return f"Last sent: {seconds // 86400}d ago"

    def render(self, *, relative: bool = False) -> str:
        sent_at = self.sent_at()
        latest = self.is_most_recent()
        classes = ["last-sent-label", "small", "mt-1"]
        if latest:
            classes.extend(["last-sent-latest", "fw-semibold"])
        else:
            classes.append("text-secondary")
        sent_attr = (
            f' data-sent-at="{escape(sent_at.isoformat(), quote=True)}"'
            if sent_at is not None
            else ""
        )
        return (
            f'<div class="{" ".join(classes)}" data-side="{self.side.value}" '
            f'data-relative="{str(relative).lower()}" '
            f'data-latest="{str(latest).lower()}"{sent_attr}>'
            f"{escape(self.format(sent_at, relative=relative))}</div>"
        )
