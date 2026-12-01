"""Explicit selection of one history turn or a contiguous range."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from mediatrix.domain.conversation_turn import ConversationTurn


@dataclass(frozen=True)
class HistorySelection:
    """Zero-based inclusive range into an ordered conversation log."""

    start_index: int
    end_index: int

    def __post_init__(self) -> None:
        if not isinstance(self.start_index, int) or not isinstance(self.end_index, int):
            raise ValueError("history selection indices must be integers")
        if self.start_index < 0 or self.end_index < 0:
            raise ValueError("history selection indices must be non-negative")
        if self.end_index < self.start_index:
            raise ValueError(
                "history selection end_index must be >= start_index "
                f"(got {self.start_index}..{self.end_index})"
            )

    @classmethod
    def from_mapping(cls, data: object) -> HistorySelection:
        """Parse a selection from an API JSON object."""
        if not isinstance(data, dict):
            raise ValueError("history selection must be a JSON object")
        if "start_index" in data and "end_index" in data:
            return cls(int(data["start_index"]), int(data["end_index"]))
        if "index" in data:
            index = int(data["index"])
            return cls(index, index)
        raise ValueError(
            "history selection requires 'index' or 'start_index' and 'end_index'"
        )

    def extract_text(self, turns: Sequence[ConversationTurn]) -> str:
        """Validate the selection against turns and return joined reply text."""
        if not turns:
            raise ValueError("history is empty; nothing to restore")
        if self.end_index >= len(turns):
            raise ValueError(
                f"history selection {self.start_index}..{self.end_index} "
                f"is out of range for {len(turns)} turn(s)"
            )
        selected = turns[self.start_index : self.end_index + 1]
        return "\n\n".join(turn.reply for turn in selected)
