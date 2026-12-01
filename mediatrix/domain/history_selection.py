"""Explicit selection of one history message or an inclusive contiguous range."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from mediatrix.domain.conversation_turn import (
    ConversationTurn, HistoryMessage, flatten_history_messages, parse_history_message_id,
)
from mediatrix.domain.model_side import ModelSide


@dataclass(frozen=True)
class HistorySelection:
    side: ModelSide
    start_id: str
    end_id: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "side", ModelSide.from_value(self.side))
        parse_history_message_id(self.start_id)
        parse_history_message_id(self.end_id)

    @classmethod
    def from_mapping(cls, data: object) -> HistorySelection:
        if not isinstance(data, dict):
            raise ValueError("history selection must be a JSON object")
        if "side" not in data:
            raise ValueError("history selection requires 'side'")
        side = ModelSide.from_value(data["side"])
        if "start_id" in data and "end_id" in data:
            return cls(side, str(data["start_id"]), str(data["end_id"]))
        if "message_id" in data:
            message_id = str(data["message_id"])
            return cls(side, message_id, message_id)
        if "message_ids" in data:
            ids = data["message_ids"]
            if not isinstance(ids, (list, tuple)) or not ids:
                raise ValueError("message_ids must be a non-empty list")
            return cls(side, str(ids[0]), str(ids[-1]))
        raise ValueError("history selection requires 'message_id', 'message_ids', or 'start_id' and 'end_id'")

    def to_mapping(self) -> dict[str, str]:
        return {"side": self.side.value, "start_id": self.start_id, "end_id": self.end_id}

    def resolve_messages(
        self, turns: Sequence[ConversationTurn], *, expected_side: ModelSide | None = None,
    ) -> list[HistoryMessage]:
        target = ModelSide.from_value(expected_side) if expected_side is not None else self.side
        if self.side is not target:
            raise ValueError(f"history selection side {self.side.value!r} does not match requested side {target.value!r}")
        if not turns:
            raise ValueError("history is empty; nothing to restore")
        for turn in turns:
            if turn.side is not target:
                raise ValueError(f"history turn side {turn.side.value!r} does not match requested side {target.value!r}")
            if turn.id is None:
                raise ValueError("history turns require stable ids for selection")
        messages = flatten_history_messages(turns)
        by_id = {message.id: index for index, message in enumerate(messages)}
        for message_id in (self.start_id, self.end_id):
            if message_id not in by_id:
                raise ValueError(f"unknown history message id {message_id!r}")
        start, end = by_id[self.start_id], by_id[self.end_id]
        if end < start:
            raise ValueError(f"history selection end {self.end_id!r} precedes start {self.start_id!r}")
        return messages[start : end + 1]

    def extract_text(
        self, turns: Sequence[ConversationTurn], *, expected_side: ModelSide | None = None,
    ) -> str:
        return "\n\n".join(message.text for message in self.resolve_messages(turns, expected_side=expected_side))
