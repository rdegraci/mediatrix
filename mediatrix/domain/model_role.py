"""Standing role label, description, and system briefing for one model side."""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import Enum
from typing import Any, Mapping


class ResponseDisplayPreference(str, Enum):
    """How the working panel presents model output for a side."""

    FINAL_RESULT_ONLY = "final_result_only"
    LIVE_STREAM = "live_stream"


@dataclass(frozen=True)
class ModelRole:
    """Represent the standing role and briefing for one model."""

    label: str
    description: str
    system_prompt: str

    def __post_init__(self) -> None:
        if not isinstance(self.label, str):
            raise ValueError("role label must be a string")
        if not isinstance(self.description, str):
            raise ValueError("role description must be a string")
        if not isinstance(self.system_prompt, str):
            raise ValueError("system prompt must be a string")
        if not self.label.strip():
            raise ValueError("role label must not be empty")

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> ModelRole:
        """Build a role from a settings mapping fragment.

        Explicit non-string values are rejected, including when supplied via
        aliases (``label``, ``standing_prompt``). Omitted optional fields keep
        their empty-string defaults.
        """
        return cls(
            label=_string_field(
                data,
                keys=("role_label", "label"),
                default="",
                field_name="role label",
            ),
            description=_string_field(
                data,
                keys=("description",),
                default="",
                field_name="role description",
            ),
            system_prompt=_string_field(
                data,
                keys=("system_prompt", "standing_prompt"),
                default="",
                field_name="system prompt",
            ),
        )

    def to_mapping(self) -> dict[str, str]:
        """Serialize role fields for persistence and API responses."""
        return {
            "role_label": self.label,
            "description": self.description,
            "system_prompt": self.system_prompt,
        }

    def standing_system_text(self) -> str:
        """Format standing role, description, and briefing for request context."""
        parts: list[str] = [f"Role: {self.label}"]
        if self.description.strip():
            parts.append(f"Description: {self.description.strip()}")
        if self.system_prompt.strip():
            parts.append(self.system_prompt.strip())
        return "\n\n".join(parts)


def _string_field(
    data: Mapping[str, Any],
    *,
    keys: tuple[str, ...],
    default: str,
    field_name: str,
) -> str:
    """Return the first present key as a string, or ``default`` when omitted."""
    for key in keys:
        if key in data:
            value = data[key]
            if not isinstance(value, str):
                raise ValueError(f"{field_name} must be a string")
            return value
    return default


def parse_response_display(value: object) -> ResponseDisplayPreference:
    """Validate and normalize a response display preference."""
    if isinstance(value, ResponseDisplayPreference):
        return value
    if isinstance(value, str):
        normalized = value.strip().lower()
        try:
            return ResponseDisplayPreference(normalized)
        except ValueError as exc:
            allowed = ", ".join(p.value for p in ResponseDisplayPreference)
            raise ValueError(
                f"Invalid response_display {value!r}; expected one of: {allowed}"
            ) from exc
    raise ValueError(
        f"Invalid response_display {value!r}; expected a string preference"
    )


def parse_generation_parameters(value: object) -> dict[str, float | int]:
    """Validate generation parameters used when calling a model."""
    if value is None:
        return {}
    if not isinstance(value, Mapping):
        raise ValueError("generation_parameters must be a mapping")

    parsed: dict[str, float | int] = {}
    for key, raw in value.items():
        if not isinstance(key, str) or not key.strip():
            raise ValueError("generation_parameters keys must be non-empty strings")
        if isinstance(raw, bool) or not isinstance(raw, (int, float)):
            raise ValueError(
                f"generation_parameters[{key!r}] must be a number, got {raw!r}"
            )
        if key == "temperature":
            temperature = float(raw)
            if not math.isfinite(temperature):
                raise ValueError("temperature must be a finite number")
            if temperature < 0.0 or temperature > 2.0:
                raise ValueError("temperature must be between 0.0 and 2.0")
            parsed[key] = temperature
        elif key == "max_tokens":
            # Reject non-finite and fractions before int() truncates.
            if isinstance(raw, float) and (
                not math.isfinite(raw) or not raw.is_integer()
            ):
                raise ValueError("max_tokens must be a positive integer")
            max_tokens = int(raw)
            if max_tokens < 1:
                raise ValueError("max_tokens must be a positive integer")
            parsed[key] = max_tokens
        elif key == "top_p":
            top_p = float(raw)
            if not math.isfinite(top_p):
                raise ValueError("top_p must be a finite number")
            if top_p <= 0.0 or top_p > 1.0:
                raise ValueError("top_p must be between 0.0 (exclusive) and 1.0")
            parsed[key] = top_p
        else:
            # Allow additional numeric knobs without inventing semantics.
            # Reject NaN/infinity: they pass no range gate and are not JSON-safe.
            if isinstance(raw, float) and not math.isfinite(raw):
                raise ValueError(
                    f"generation_parameters[{key!r}] must be a finite number"
                )
            if isinstance(raw, float) and raw.is_integer():
                parsed[key] = int(raw)
            else:
                parsed[key] = raw
    return parsed
