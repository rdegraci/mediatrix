"""Multi-round Built-In coding harness turn for an explicit Send."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from mediatrix.application.apply_capability_reminders import apply_capability_reminders
from mediatrix.domain.capability_flags import CapabilityFlags
from mediatrix.domain.conversation_turn import ConversationTurn
from mediatrix.domain.model_role import ModelRole
from mediatrix.infrastructure.built_in_harness import (
    openai_tool_schemas,
    require_cwd_for_harness,
    run_commands_enabled,
    run_tool_call,
    write_files_enabled,
)
from mediatrix.infrastructure.harness_context import HarnessContext
from mediatrix.infrastructure.llm_client import LlmClient
from mediatrix.infrastructure.openai_compatible import (
    ChatCompletionResult,
    PreparedChatRequest,
)
from mediatrix.infrastructure.provider_clients import llm_client_for_provider
from mediatrix.infrastructure.stream_buffer import StreamEvent

logger = logging.getLogger(__name__)

MAX_ROUNDS = 32

ModelComplete = Callable[[PreparedChatRequest], ChatCompletionResult]


class HarnessRoundLimitReached(RuntimeError):
    """Raised when the harness exhausts max tool rounds without a final reply."""


def seed_harness_context(
    *,
    settings: Mapping[str, Any],
    history: Sequence[ConversationTurn],
    composed_user_text: str,
) -> HarnessContext:
    """Build the starting transcript for one Send under Built-In harness."""
    cwd = require_cwd_for_harness(dict(settings))
    role = ModelRole.from_mapping(settings)
    flags = CapabilityFlags.from_mapping(settings.get("capability_flags"))
    instructions = apply_capability_reminders(
        role.standing_system_text(),
        flags,
        cwd=cwd,
        harness=str(settings.get("harness", "built_in")),
        write_files=write_files_enabled(settings),
        run_commands=run_commands_enabled(settings),
        model=str(settings.get("model", "") or ""),
    )
    context = HarnessContext(instructions)
    prior: list[dict[str, Any]] = []
    for turn in history:
        prior.append({"role": "user", "content": turn.submission})
        prior.append({"role": "assistant", "content": turn.reply})
    prior.append({"role": "user", "content": composed_user_text})
    context.update(prior)
    return context


def run_harness_turn(
    *,
    settings: Mapping[str, Any],
    history: Sequence[ConversationTurn],
    composed_user_text: str,
    model: str | None = None,
    client: LlmClient | None = None,
    complete: ModelComplete | None = None,
    max_rounds: int = MAX_ROUNDS,
) -> tuple[str, list[StreamEvent]]:
    """Run the Built-In tool loop and return final text plus raw stream events."""
    cwd = require_cwd_for_harness(dict(settings))
    allow_writes = write_files_enabled(settings)
    allow_commands = run_commands_enabled(settings)
    model_name = model if model is not None else str(settings.get("model", "")).strip()
    if not model_name:
        raise ValueError("target settings require a non-empty model")

    if complete is None:
        active_client = client or llm_client_for_provider(
            str(settings.get("provider", "openai"))
        )

        def complete(prepared: PreparedChatRequest) -> ChatCompletionResult:
            return active_client.complete(prepared)

    context = seed_harness_context(
        settings=settings,
        history=history,
        composed_user_text=composed_user_text,
    )
    generation = settings.get("generation_parameters") or {}
    if not isinstance(generation, Mapping):
        raise ValueError("generation_parameters must be a mapping")
    parameters = dict(generation)
    parameters["tools"] = openai_tool_schemas(
        write_files=allow_writes,
        run_commands=allow_commands,
    )
    parameters["tool_choice"] = "auto"

    events: list[StreamEvent] = []
    for round_index in range(max_rounds):
        prepared = PreparedChatRequest(
            model=model_name,
            messages=tuple(context.as_messages()),
            stream=False,
            parameters=parameters,
        )
        result = complete(prepared)
        if result.tool_calls:
            assistant_message: dict[str, Any] = {
                "role": "assistant",
                "content": result.content or "",
                "tool_calls": [dict(call) for call in result.tool_calls],
            }
            context.update([assistant_message])
            tool_messages: list[dict[str, Any]] = []
            for call in result.tool_calls:
                call_id = str(call.get("id", ""))
                function = call.get("function") if isinstance(call.get("function"), Mapping) else {}
                name = str(function.get("name", ""))
                arguments = function.get("arguments", "{}")
                events.append(
                    StreamEvent.tool(
                        f"{name}({arguments})",
                        raw=json.dumps(dict(call), sort_keys=True),
                    )
                )
                tool_result = run_tool_call(
                    {
                        "id": call_id,
                        "tool": name,
                        "arguments": arguments,
                    },
                    cwd=cwd,
                    write_files=allow_writes,
                    run_commands=allow_commands,
                )
                content = json.dumps(tool_result, sort_keys=True)
                events.append(StreamEvent.tool(content, raw=content))
                tool_messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call_id,
                        "content": content,
                    }
                )
            context.update(tool_messages)
            logger.info(
                "Harness round %s executed %s tool call(s)",
                round_index + 1,
                len(result.tool_calls),
            )
            continue

        reply = result.content or ""
        events.append(StreamEvent.answer(reply))
        events.append(StreamEvent.done())
        return reply, events

    raise HarnessRoundLimitReached(
        f"Built-In harness exceeded max_rounds ({max_rounds}) without a final reply."
    )
