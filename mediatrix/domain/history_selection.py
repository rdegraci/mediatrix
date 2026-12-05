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
    message_ids: tuple[str, ...] | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "side", ModelSide.from_value(self.side))
        parse_history_message_id(self.start_id)
        parse_history_message_id(self.end_id)
        if self.message_ids is not None:
            if not isinstance(self.message_ids, tuple) or not self.message_ids:
                raise ValueError("message_ids must be a non-empty list")
            normalized = tuple(str(message_id) for message_id in self.message_ids)
            for message_id in normalized:
                parse_history_message_id(message_id)
            if normalized[0] != self.start_id or normalized[-1] != self.end_id:
                raise ValueError(
                    "message_ids endpoints must match start_id and end_id",
                )
            object.__setattr__(self, "message_ids", normalized)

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
            normalized = tuple(str(message_id) for message_id in ids)
            return cls(side, normalized[0], normalized[-1], message_ids=normalized)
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
        if self.message_ids is not None:
            return self._resolve_exact_message_ids(messages, by_id)
        for message_id in (self.start_id, self.end_id):
            if message_id not in by_id:
                raise ValueError(f"unknown history message id {message_id!r}")
        start, end = by_id[self.start_id], by_id[self.end_id]
        if end < start:
            raise ValueError(f"history selection end {self.end_id!r} precedes start {self.start_id!r}")
        return messages[start : end + 1]

    def _resolve_exact_message_ids(
        self,
        messages: Sequence[HistoryMessage],
        by_id: dict[str, int],
    ) -> list[HistoryMessage]:
        """Require message_ids to equal one ordered contiguous slice on this side."""
        assert self.message_ids is not None
        for message_id in self.message_ids:
            if message_id not in by_id:
                raise ValueError(f"unknown history message id {message_id!r}")
        start = by_id[self.message_ids[0]]
        end = by_id[self.message_ids[-1]]
        if end < start:
            raise ValueError(
                f"history selection end {self.message_ids[-1]!r} precedes "
                f"start {self.message_ids[0]!r}",
            )
        selected = list(messages[start : end + 1])
        selected_ids = [message.id for message in selected]
        if selected_ids != list(self.message_ids):
            raise ValueError(
                "message_ids must be an ordered contiguous sequence on the requested side",
            )
        return selected

    def extract_text(
        self, turns: Sequence[ConversationTurn], *, expected_side: ModelSide | None = None,
    ) -> str:
        return "\n\n".join(message.text for message in self.resolve_messages(turns, expected_side=expected_side))
