"""Whether the one-off instruction is prepended or appended to the source."""

from __future__ import annotations

from enum import Enum


class ComposeMode(str, Enum):
    """Specify whether the one-off instruction is prepended or appended."""

    PREPEND = "prepend"
    APPEND = "append"

    @classmethod
    def from_value(cls, value: object) -> ComposeMode:
        """Parse a compose mode from a string or enum value."""
        if isinstance(value, ComposeMode):
            return value
        if isinstance(value, str):
            normalized = value.strip().lower()
            try:
                return cls(normalized)
            except ValueError as exc:
                raise ValueError(
                    f"Invalid compose mode {value!r}; expected 'prepend' or 'append'"
                ) from exc
        raise ValueError(
            f"Invalid compose mode {value!r}; expected 'prepend' or 'append'"
        )
