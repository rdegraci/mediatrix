"""Ordered conversation log entry for one model side."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Mapping

from mediatrix.domain.model_side import ModelSide


@dataclass(frozen=True)
class ConversationTurn:
    """A submission and model reply in the target side's conversation log."""

    side: ModelSide
    submission: str
    reply: str
    created_at: datetime

    def __post_init__(self) -> None:
        object.__setattr__(self, "side", ModelSide.from_value(self.side))
        if not isinstance(self.submission, str):
            raise ValueError("submission must be a string")
        if not isinstance(self.reply, str):
            raise ValueError("reply must be a string")
        if not isinstance(self.created_at, datetime):
            raise ValueError("created_at must be a datetime")
        if self.created_at.tzinfo is None:
            object.__setattr__(
                self,
                "created_at",
                self.created_at.replace(tzinfo=timezone.utc),
            )

    def to_mapping(self) -> dict[str, Any]:
        """Serialize the turn for persistence and API responses."""
        return {
            "side": self.side.value,
            "submission": self.submission,
            "reply": self.reply,
            "created_at": self.created_at.isoformat(),
        }

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> ConversationTurn:
        """Build a turn from a stored mapping."""
        created_raw = data.get("created_at")
        if isinstance(created_raw, datetime):
            created_at = created_raw
        elif isinstance(created_raw, str):
            created_at = datetime.fromisoformat(created_raw)
        else:
            raise ValueError("created_at is required")
        return cls(
            side=ModelSide.from_value(data.get("side", data.get("model_side"))),
            submission=str(data.get("submission", data.get("user", ""))),
            reply=str(data.get("reply", data.get("assistant", ""))),
            created_at=created_at,
        )
