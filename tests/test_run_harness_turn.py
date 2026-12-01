"""Built-In harness turn loop with a mocked model completer."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest

from mediatrix.application.run_harness_turn import (
    HarnessRoundLimitReached,
    run_harness_turn,
)
from mediatrix.domain.conversation_turn import ConversationTurn
from mediatrix.domain.model_side import ModelSide
from mediatrix.infrastructure.openai_compatible import (
    ChatCompletionResult,
    PreparedChatRequest,
)


def _settings(tmp_path: Path, **overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "role_label": "Developer",
        "description": "",
        "system_prompt": "Implement carefully.",
        "provider": "openai",
        "model": "gpt-test",
        "cwd": str(tmp_path),
        "harness": "built_in",
        "generation_parameters": {"temperature": 0.1, "max_tokens": 256},
        "capability_flags": {
            "has_source_code_access": True,
            "can_use_tools": True,
        },
        "response_display": "final_result_only",
    }
    payload.update(overrides)
    return payload


def test_harness_turn_tool_then_final(tmp_path: Path) -> None:
    calls: list[PreparedChatRequest] = []

    def complete(prepared: PreparedChatRequest) -> ChatCompletionResult:
        calls.append(prepared)
        if len(calls) == 1:
            return ChatCompletionResult(
                content="",
                finish_reason="tool_calls",
                tool_calls=(
                    {
                        "id": "call_1",
                        "type": "function",
                        "function": {
                            "name": "write_file",
                            "arguments": '{"path": "out.txt", "content": "done"}',
                        },
                    },
                ),
            )
        return ChatCompletionResult(content="wrote out.txt", finish_reason="stop")

    reply, events = run_harness_turn(
        settings=_settings(tmp_path),
        history=(),
        composed_user_text="create out.txt",
        complete=complete,
    )
    assert reply == "wrote out.txt"
    assert (tmp_path / "out.txt").read_text(encoding="utf-8") == "done"
    assert any(event.kind.value == "tool" for event in events)
    assert events[-1].kind.value == "done"
    assert calls[0].parameters.get("tools")


def test_harness_turn_empty_cwd_fails(tmp_path: Path) -> None:
    with pytest.raises(RuntimeError, match="non-empty cwd"):
        run_harness_turn(
            settings=_settings(tmp_path, cwd=""),
            history=(),
            composed_user_text="hi",
            complete=lambda prepared: ChatCompletionResult(content="x"),
        )


def test_harness_turn_round_limit(tmp_path: Path) -> None:
    def always_tools(prepared: PreparedChatRequest) -> ChatCompletionResult:
        return ChatCompletionResult(
            content="",
            finish_reason="tool_calls",
            tool_calls=(
                {
                    "id": "call_x",
                    "type": "function",
                    "function": {
                        "name": "echo",
                        "arguments": '{"text": "loop"}',
                    },
                },
            ),
        )

    with pytest.raises(HarnessRoundLimitReached):
        run_harness_turn(
            settings=_settings(tmp_path),
            history=(
                ConversationTurn(
                    ModelSide.B,
                    "earlier",
                    "reply",
                    datetime.now(timezone.utc),
                    id=1,
                ),
            ),
            composed_user_text="loop forever",
            complete=always_tools,
            max_rounds=2,
        )
