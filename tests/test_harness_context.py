"""Budgeted harness transcript pruning."""

from __future__ import annotations

import pytest

from mediatrix.infrastructure.harness_context import (
    ContextBudgetExceeded,
    HarnessContext,
)


def test_keeps_system_and_latest_user() -> None:
    context = HarnessContext("sys", budget=20, keep_last=1)
    context.update(
        [
            {"role": "user", "content": "old-user-message"},
            {"role": "assistant", "content": "old-assistant-message"},
            {"role": "user", "content": "new"},
        ]
    )
    roles = [message["role"] for message in context.as_messages()]
    assert roles[0] == "system"
    assert "new" in context.as_messages()[-1]["content"]
    assert all(
        message.get("content") != "old-user-message"
        for message in context.as_messages()
    )


def test_drops_unprotected_tool_pairs() -> None:
    # Budget fits system + latest user + last tool pair, but not the older pair.
    context = HarnessContext("sys", budget=120, keep_last=1)
    context.update(
        [
            {"role": "user", "content": "ask"},
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": "1",
                        "function": {
                            "name": "echo",
                            "arguments": '{"text":"old"}',
                        },
                    },
                ],
            },
            {
                "role": "tool",
                "tool_call_id": "1",
                "content": "old-result-" + ("x" * 80),
            },
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": "2",
                        "function": {
                            "name": "echo",
                            "arguments": '{"text":"new"}',
                        },
                    },
                ],
            },
            {"role": "tool", "tool_call_id": "2", "content": "keep-me"},
        ]
    )
    contents = [message.get("content") for message in context.as_messages()]
    assert "keep-me" in contents
    assert not any(
        isinstance(content, str) and content.startswith("old-result-")
        for content in contents
    )


def test_protected_over_budget_raises() -> None:
    with pytest.raises(ContextBudgetExceeded):
        HarnessContext("x" * 20, budget=10)
