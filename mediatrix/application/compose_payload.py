"""Compose user text and assemble standing request context for an explicit Send."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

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
    mediation = MediationMessage.from_value(message, mode=mode)
    return mediation.compose_with(source_text, mode)


def compose_payload(
    source: WorkingArtifact | str,
    message: MediationMessage | str,
    mode: ComposeMode | str,
    *,
    target_settings: Mapping[str, Any],
    history: Sequence[ConversationTurn] = (),
    stream: bool = False,
) -> PreparedChatRequest:
    """Compose user text and assemble a request from target-side settings only.

    Includes the target's standing role, description, system prompt, model,
    generation parameters, and capability reminders. Does not submit a request
    or invoke tools.
    """
    if not isinstance(target_settings, Mapping):
        raise ValueError("target_settings must be a mapping")

    user_text = compose_user_text(source, message, mode)

    model = target_settings.get("model")
    if not isinstance(model, str) or not model.strip():
        raise ValueError("target settings require a non-empty model")

    role = ModelRole.from_mapping(target_settings)
    flags = CapabilityFlags.from_mapping(
        target_settings.get("capability_flags")  # type: ignore[arg-type]
    )
    system_content = apply_capability_reminders(role.standing_system_text(), flags)

    messages: list[dict[str, str]] = []
    if system_content.strip():
        messages.append({"role": "system", "content": system_content})
    for turn in history:
        messages.append({"role": "user", "content": turn.submission})
        messages.append({"role": "assistant", "content": turn.reply})
    messages.append({"role": "user", "content": user_text})

    generation_parameters = target_settings.get("generation_parameters") or {}
    if not isinstance(generation_parameters, Mapping):
        raise ValueError("generation_parameters must be a mapping")

    return PreparedChatRequest(
        model=model,
        messages=tuple(messages),
        stream=stream,
        parameters=dict(generation_parameters),
    )
