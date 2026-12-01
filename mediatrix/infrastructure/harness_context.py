"""Budgeted multi-round transcript for the Built-In coding harness."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any


DEFAULT_BUDGET = 120_000
DEFAULT_KEEP_LAST = 6


class ContextBudgetExceeded(Exception):
    """Raised when protected messages alone exceed the context budget."""


def _message_size(message: Mapping[str, Any]) -> int:
    content = message.get("content", "")
    if isinstance(content, str):
        size = len(content)
    else:
        size = len(str(content))
    tool_calls = message.get("tool_calls")
    if tool_calls is not None:
        size += len(str(tool_calls))
    return size


def _tool_call_ids(message: Mapping[str, Any]) -> set[str]:
    raw = message.get("tool_calls")
    if not isinstance(raw, list):
        return set()
    ids: set[str] = set()
    for item in raw:
        if isinstance(item, Mapping) and item.get("id") is not None:
            ids.add(str(item["id"]))
    return ids


class HarnessContext:
    """Ordered chat transcript with budget pruning for OpenAI-style messages."""

    def __init__(
        self,
        instructions: str,
        *,
        budget: int = DEFAULT_BUDGET,
        keep_last: int = DEFAULT_KEEP_LAST,
    ) -> None:
        if not isinstance(instructions, str):
            raise TypeError("instructions must be a string")
        if len(instructions) > budget:
            raise ContextBudgetExceeded("Instructions exceed the budget")
        self.budget = budget
        self.keep_last = keep_last
        self.transcript: list[dict[str, Any]] = [
            {"role": "system", "content": instructions}
        ]

    def update(self, messages: Sequence[Mapping[str, Any]]) -> None:
        """Append messages then prune until under budget."""
        candidate = self.transcript + [dict(message) for message in messages]
        protected = self._protected_indexes(candidate)
        dropped: set[int] = set()
        sizes = [_message_size(message) for message in candidate]
        total = sum(sizes)

        # Drop unprotected messages from oldest to newest until under budget.
        for index in range(len(candidate)):
            if total <= self.budget:
                break
            if index in protected or index in dropped:
                continue
            dropped.add(index)
            total -= sizes[index]

        if total > self.budget:
            raise ContextBudgetExceeded("Protected messages exceed the budget")

        self.transcript = [
            message
            for index, message in enumerate(candidate)
            if index not in dropped
        ]

    def as_messages(self) -> list[dict[str, Any]]:
        return [dict(message) for message in self.transcript]

    def _protected_indexes(self, candidate: Sequence[Mapping[str, Any]]) -> set[int]:
        protected: set[int] = set()
        latest_user: int | None = None
        tool_indexes: list[int] = []
        for index, message in enumerate(candidate):
            role = str(message.get("role", ""))
            if role == "system":
                protected.add(index)
            elif role == "user":
                latest_user = index
            elif role == "tool":
                tool_indexes.append(index)
        if latest_user is not None:
            protected.add(latest_user)

        keep = tool_indexes[-self.keep_last :] if self.keep_last > 0 else []
        protected.update(keep)

        # Keep assistant messages that own protected tool results.
        needed_ids = {
            str(candidate[index].get("tool_call_id", ""))
            for index in keep
        }
        for index, message in enumerate(candidate):
            if str(message.get("role", "")) != "assistant":
                continue
            if _tool_call_ids(message) & needed_ids:
                protected.add(index)
        return protected
