"""Per-side capability declarations and standardized reminder text.

Flags describe standing context for request composition. They grant no
capabilities and never invoke tools.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

SOURCE_CODE_ACCESS_REMINDER = (
    "Capability reminder: this side is configured with source-code access. "
    "The flag describes standing context only and grants no capabilities."
)

CAN_USE_TOOLS_REMINDER = (
    "Capability reminder: this side is configured as able to use tools. "
    "The flag describes standing context only and grants no capabilities."
)


@dataclass(frozen=True)
class CapabilityFlags:
    """Represent configured capability reminders for a model."""

    has_source_code_access: bool = False
    can_use_tools: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.has_source_code_access, bool):
            raise ValueError("has_source_code_access must be a boolean")
        if not isinstance(self.can_use_tools, bool):
            raise ValueError("can_use_tools must be a boolean")

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any] | None) -> CapabilityFlags:
        """Build flags from a settings mapping fragment."""
        if data is None:
            return cls()
        if not isinstance(data, Mapping):
            raise ValueError("capability_flags must be a mapping")

        return cls(
            has_source_code_access=_as_bool(
                data.get("has_source_code_access", False),
                "has_source_code_access",
            ),
            can_use_tools=_as_bool(
                data.get("can_use_tools", False),
                "can_use_tools",
            ),
        )

    def to_mapping(self) -> dict[str, bool]:
        """Serialize flag fields for persistence and API responses."""
        return {
            "has_source_code_access": self.has_source_code_access,
            "can_use_tools": self.can_use_tools,
        }

    def reminder_texts(self) -> tuple[str, ...]:
        """Return standardized reminder lines for enabled flags only."""
        reminders: list[str] = []
        if self.has_source_code_access:
            reminders.append(SOURCE_CODE_ACCESS_REMINDER)
        if self.can_use_tools:
            reminders.append(CAN_USE_TOOLS_REMINDER)
        return tuple(reminders)


def _as_bool(value: object, field_name: str) -> bool:
    if isinstance(value, bool):
        return value
    raise ValueError(f"{field_name} must be a boolean")
