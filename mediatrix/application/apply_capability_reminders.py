"""Attach standardized capability reminder text to a standing system prompt."""

from __future__ import annotations

from mediatrix.domain.capability_flags import (
    CAN_USE_TOOLS_REMINDER,
    CapabilityFlags,
)


NO_DISK_ACCESS_REMINDER = (
    "Capability reminder: this side has no cwd and must not assume "
    "disk or source-code visibility."
)


def disk_cwd_reminder(cwd: str) -> str:
    """Return the standing reminder for a configured workspace cwd."""
    return (
        f"Capability reminder: this side may read files under cwd {cwd}. "
        "Stay within that directory. This setting describes standing context "
        "only and grants no tools by itself."
    )


def apply_capability_reminders(
    system_prompt: str,
    flags: CapabilityFlags | dict[str, object],
    *,
    cwd: str = "",
) -> str:
    """Append reminders for cwd/disk access and enabled tool flags."""
    if not isinstance(system_prompt, str):
        raise ValueError("system_prompt must be a string")
    if not isinstance(cwd, str):
        raise ValueError("cwd must be a string")
    capability_flags = (
        flags if isinstance(flags, CapabilityFlags) else CapabilityFlags.from_mapping(flags)
    )
    cwd_text = cwd.strip()
    reminders: list[str] = []
    if cwd_text:
        reminders.append(disk_cwd_reminder(cwd_text))
    else:
        reminders.append(NO_DISK_ACCESS_REMINDER)
    if capability_flags.can_use_tools:
        reminders.append(CAN_USE_TOOLS_REMINDER)
    reminder_block = "\n".join(reminders)
    if not system_prompt.strip():
        return reminder_block
    return f"{system_prompt.rstrip()}\n\n{reminder_block}"
