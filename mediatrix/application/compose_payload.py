"""Compose user text and assemble standing request context for an explicit Send."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, overload

from mediatrix.application.apply_capability_reminders import apply_capability_reminders
from mediatrix.domain.capability_flags import CapabilityFlags
from mediatrix.domain.compose_mode import ComposeMode
from mediatrix.domain.conversation_turn import ConversationTurn
from mediatrix.domain.mediation_message import MediationMessage
from mediatrix.domain.model_role import ModelRole
from mediatrix.domain.working_artifact import WorkingArtifact
from mediatrix.infrastructure.openai_compatible import PreparedChatRequest


def compose_user_text(
    source: WorkingArtifact | str,
    message: MediationMessage | str,
    mode: ComposeMode | str,
) -> str:
    """Delegate text composition to the Domain using ComposeMode."""
    source_text = source.text if isinstance(source, WorkingArtifact) else str(source)
    return MediationMessage.from_value(message, mode=mode).compose_with(source_text)


@overload
def compose_payload(
    source: WorkingArtifact | str, message: MediationMessage | str, mode: ComposeMode | str,
) -> str: ...


@overload
def compose_payload(
    source: WorkingArtifact | str, message: MediationMessage | str, mode: ComposeMode | str,
    *, target_settings: Mapping[str, Any], history: Sequence[ConversationTurn] = (),
    stream: bool = False,
) -> PreparedChatRequest: ...


def compose_payload(
    source: WorkingArtifact | str,
    message: MediationMessage | str,
    mode: ComposeMode | str,
    *,
    target_settings: Mapping[str, Any] | None = None,
    history: Sequence[ConversationTurn] = (),
    stream: bool = False,
) -> PreparedChatRequest | str:
    """Build the target request, or return just user text for text-only callers."""
    user_text = compose_user_text(source, message, mode)
    if target_settings is None:
        return user_text
    if not isinstance(target_settings, Mapping):
        raise ValueError("target_settings must be a mapping")

    model = target_settings.get("model")
    if not isinstance(model, str) or not model.strip():
        raise ValueError("target settings require a non-empty model")
    role = ModelRole.from_mapping(target_settings)
    flags = CapabilityFlags.from_mapping(target_settings.get("capability_flags"))
    cwd = str(target_settings.get("cwd", "") or "")
    harness = str(target_settings.get("harness", "none") or "none")
    write_files = bool(target_settings.get("write_files"))
    run_commands = bool(target_settings.get("run_commands"))
    system_content = apply_capability_reminders(
        role.standing_system_text(),
        flags,
        cwd=cwd,
        harness=harness,
        write_files=write_files,
        run_commands=run_commands,
        model=str(target_settings.get("model", "") or ""),
    )
    messages: list[dict[str, str]] = []
    if system_content.strip():
        messages.append({"role": "system", "content": system_content})
    for turn in history:
        messages.extend((
            {"role": "user", "content": turn.submission},
            {"role": "assistant", "content": turn.reply},
        ))
    messages.append({"role": "user", "content": user_text})
    parameters = target_settings.get("generation_parameters") or {}
    if not isinstance(parameters, Mapping):
        raise ValueError("generation_parameters must be a mapping")
    return PreparedChatRequest(
        model=model, messages=tuple(messages), stream=stream, parameters=dict(parameters)
    )
