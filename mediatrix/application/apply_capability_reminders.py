"""Attach standardized capability reminder text to a standing system prompt."""

from __future__ import annotations

from mediatrix.domain.capability_flags import CapabilityFlags
from mediatrix.domain.coding_harness import CodingHarness
from mediatrix.infrastructure.built_in_harness import harness_system_note


NO_DISK_ACCESS_REMINDER = (
    "Capability reminder: this side has no cwd and must not assume "
    "disk or source-code visibility."
)

NO_HARNESS_REMINDER = (
    "Harness: None — no coding harness tools are attached for this side."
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
    harness: str | CodingHarness = CodingHarness.NONE,
) -> str:
    """Append cwd/harness context plus standardized reminders for enabled flags."""
    if not isinstance(system_prompt, str):
        raise ValueError("system_prompt must be a string")
    if not isinstance(cwd, str):
        raise ValueError("cwd must be a string")
    if isinstance(flags, CapabilityFlags):
        resolved_flags = flags
    elif isinstance(flags, dict):
        resolved_flags = CapabilityFlags.from_mapping(flags)
    else:
        raise ValueError("flags must be CapabilityFlags or a mapping")

    selected = CodingHarness.from_value(harness)
    cwd_text = cwd.strip()
    reminders: list[str] = []
    if cwd_text:
        reminders.append(disk_cwd_reminder(cwd_text))
    else:
        reminders.append(NO_DISK_ACCESS_REMINDER)
    if selected is CodingHarness.BUILT_IN:
        reminders.append(harness_system_note(cwd=cwd_text))
    else:
        reminders.append(NO_HARNESS_REMINDER)
    reminders.extend(resolved_flags.reminder_texts())
    reminder_block = "\n".join(reminders)
    if not system_prompt.strip():
        return reminder_block
    return f"{system_prompt.rstrip()}\n\n{reminder_block}"
