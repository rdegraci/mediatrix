"""Explicit selection of one history message or a contiguous range."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from mediatrix.domain.conversation_turn import (
    ConversationTurn,
    HistoryMessage,
    flatten_history_messages,
    parse_history_message_id,
)
from mediatrix.domain.model_side import ModelSide


@dataclass(frozen=True)
class HistorySelection:
    """Stable message-id range into one side's ordered conversation log."""

    side: ModelSide
    start_id: str
    end_id: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "side", ModelSide.from_value(self.side))
        parse_history_message_id(self.start_id)
        parse_history_message_id(self.end_id)

    @classmethod
    def from_mapping(cls, data: object) -> HistorySelection:
        """Parse a selection from an API JSON object."""
        if not isinstance(data, dict):
            raise ValueError("history selection must be a JSON object")
        if "side" not in data:
            raise ValueError("history selection requires 'side'")
        side = ModelSide.from_value(data["side"])
        if "start_id" in data and "end_id" in data:
            return cls(side=side, start_id=str(data["start_id"]), end_id=str(data["end_id"]))
        if "message_id" in data:
            message_id = str(data["message_id"])
            return cls(side=side, start_id=message_id, end_id=message_id)
        if "message_ids" in data:
            raw_ids = data["message_ids"]
            if not isinstance(raw_ids, (list, tuple)) or not raw_ids:
                raise ValueError("message_ids must be a non-empty list")
            ids = [str(item) for item in raw_ids]
            return cls(side=side, start_id=ids[0], end_id=ids[-1])
        raise ValueError(
            "history selection requires 'message_id', 'message_ids', "
            "or 'start_id' and 'end_id'"
        )

    def to_mapping(self) -> dict[str, str]:
        return {
            "side": self.side.value,
            "start_id": self.start_id,
            "end_id": self.end_id,
        }

    def resolve_messages(
        self,
        turns: Sequence[ConversationTurn],
        *,
        expected_side: ModelSide | None = None,
    ) -> list[HistoryMessage]:
        """Validate the selection against turns and return ordered messages.

        Rejects unknown ids, non-contiguous ranges, empty history, and
        selections whose side does not match the log (or expected_side).
        """
        target_side = (
            ModelSide.from_value(expected_side)
            if expected_side is not None
            else self.side
        )
        if self.side is not target_side:
            raise ValueError(
                f"history selection side {self.side.value!r} does not match "
                f"requested side {target_side.value!r}"
            )
        if not turns:
            raise ValueError("history is empty; nothing to restore")
        for turn in turns:
            if turn.side is not target_side:
                raise ValueError(
                    f"history turn side {turn.side.value!r} does not match "
                    f"requested side {target_side.value!r}"
                )
            if turn.id is None:
                raise ValueError("history turns require stable ids for selection")

        messages = flatten_history_messages(turns)
        by_id = {message.id: index for index, message in enumerate(messages)}
        if self.start_id not in by_id:
            raise ValueError(f"unknown history message id {self.start_id!r}")
        if self.end_id not in by_id:
            raise ValueError(f"unknown history message id {self.end_id!r}")

        start = by_id[self.start_id]
        end = by_id[self.end_id]
        if end < start:
            raise ValueError(
                f"history selection end {self.end_id!r} precedes start "
                f"{self.start_id!r}"
            )
        selected = messages[start : end + 1]
        for message in selected:
            if message.side is not target_side:
                raise ValueError(
                    f"cross-side history selection is not allowed "
                    f"(message {message.id!r} belongs to {message.side.value!r})"
                )
        return selected

    def extract_text(
        self,
        turns: Sequence[ConversationTurn],
        *,
        expected_side: ModelSide | None = None,
    ) -> str:
        """Validate the selection and return joined message text in order."""
        selected = self.resolve_messages(turns, expected_side=expected_side)
        return "\n\n".join(message.text for message in selected)
