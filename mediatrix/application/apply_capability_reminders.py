"""Attach standardized capability reminder text to a standing system prompt."""

from __future__ import annotations

from mediatrix.domain.capability_flags import CapabilityFlags


def apply_capability_reminders(
    system_prompt: str, flags: CapabilityFlags | dict[str, object]
) -> str:
    """Obtain reminder text from flags and attach it without invoking tools."""
    if not isinstance(system_prompt, str):
        raise ValueError("system_prompt must be a string")
    capability_flags = (
        flags
        if isinstance(flags, CapabilityFlags)
        else CapabilityFlags.from_mapping(flags)
    )
    reminders = capability_flags.reminder_texts()
    if not reminders:
        return system_prompt
    reminder_block = "\n".join(reminders)
    if not system_prompt.strip():
        return reminder_block
    return f"{system_prompt.rstrip()}\n\n{reminder_block}"
