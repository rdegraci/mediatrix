"""Ordered conversation log entry for one model side."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Literal, Mapping, Sequence

from mediatrix.domain.model_side import ModelSide

MessageKind = Literal["submission", "reply"]


def history_message_id(turn_id: int, kind: MessageKind) -> str:
    """Build a stable selection identifier for one message within a turn."""
    if not isinstance(turn_id, int) or turn_id < 1:
        raise ValueError("turn_id must be a positive integer")
    if kind not in ("submission", "reply"):
        raise ValueError(f"invalid message kind {kind!r}")
    return f"{turn_id}:{kind}"


def parse_history_message_id(message_id: str) -> tuple[int, MessageKind]:
    """Parse a stable message identifier into turn id and kind."""
    if not isinstance(message_id, str) or ":" not in message_id:
        raise ValueError(f"invalid history message id {message_id!r}")
    turn_raw, kind = message_id.rsplit(":", 1)
    try:
        turn_id = int(turn_raw)
    except ValueError as exc:
        raise ValueError(f"invalid history message id {message_id!r}") from exc
    if turn_id < 1:
        raise ValueError(f"invalid history message id {message_id!r}")
    if kind not in ("submission", "reply"):
        raise ValueError(f"invalid history message id {message_id!r}")
    return turn_id, kind  # type: ignore[return-value]


@dataclass(frozen=True)
class HistoryMessage:
    """One selectable message from a conversation turn, with a stable id."""

    id: str
    side: ModelSide
    turn_id: int
    kind: MessageKind
    text: str
    created_at: datetime

    def to_mapping(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "side": self.side.value,
            "turn_id": self.turn_id,
            "kind": self.kind,
            "text": self.text,
            "created_at": self.created_at.isoformat(),
        }


@dataclass(frozen=True)
class ConversationTurn:
    """A submission and model reply in the target side's conversation log."""

    side: ModelSide
    submission: str
    reply: str
    created_at: datetime
    id: int | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "side", ModelSide.from_value(self.side))
        if not isinstance(self.submission, str):
            raise ValueError("submission must be a string")
        if not isinstance(self.reply, str):
            raise ValueError("reply must be a string")
        if not isinstance(self.created_at, datetime):
            raise ValueError("created_at must be a datetime")
        if self.id is not None and (not isinstance(self.id, int) or self.id < 1):
            raise ValueError("id must be a positive integer when set")
        if self.created_at.tzinfo is None:
            object.__setattr__(
                self,
                "created_at",
                self.created_at.replace(tzinfo=timezone.utc),
            )

    def with_id(self, turn_id: int) -> ConversationTurn:
        """Return a copy of this turn with a stable store-assigned id."""
        return ConversationTurn(
            side=self.side,
            submission=self.submission,
            reply=self.reply,
            created_at=self.created_at,
            id=turn_id,
        )

    def messages(self) -> tuple[HistoryMessage, HistoryMessage]:
        """Expose submission then reply as ordered selectable messages."""
        if self.id is None:
            raise ValueError("conversation turn requires a stable id for messages")
        return (
            HistoryMessage(
                id=history_message_id(self.id, "submission"),
                side=self.side,
                turn_id=self.id,
                kind="submission",
                text=self.submission,
                created_at=self.created_at,
            ),
            HistoryMessage(
                id=history_message_id(self.id, "reply"),
                side=self.side,
                turn_id=self.id,
                kind="reply",
                text=self.reply,
                created_at=self.created_at,
            ),
        )

    def to_mapping(self) -> dict[str, Any]:
        """Serialize the turn for persistence and API responses."""
        payload: dict[str, Any] = {
            "side": self.side.value,
            "submission": self.submission,
            "reply": self.reply,
            "created_at": self.created_at.isoformat(),
        }
        if self.id is not None:
            payload["id"] = self.id
            payload["messages"] = [message.to_mapping() for message in self.messages()]
        return payload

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
        turn_id = data.get("id")
        return cls(
            side=ModelSide.from_value(data.get("side", data.get("model_side"))),
            submission=str(data.get("submission", data.get("user", ""))),
            reply=str(data.get("reply", data.get("assistant", ""))),
            created_at=created_at,
            id=int(turn_id) if turn_id is not None else None,
        )


def flatten_history_messages(
    turns: Sequence[ConversationTurn],
) -> list[HistoryMessage]:
    """Flatten ordered turns into ordered messages with stable identifiers."""
    messages: list[HistoryMessage] = []
    for turn in turns:
        messages.extend(turn.messages())
    return messages
