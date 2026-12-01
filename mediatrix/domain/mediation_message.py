"""Practitioner one-off instruction combined with a source artifact."""

from __future__ import annotations

from dataclasses import dataclass, field

from mediatrix.domain.compose_mode import ComposeMode


@dataclass(frozen=True)
class MediationMessage:
    """One-off instruction and the rule for combining it with source text."""

    text: str
    mode: ComposeMode = field(default=ComposeMode.APPEND)

    def __post_init__(self) -> None:
        if not isinstance(self.text, str):
            raise ValueError("mediation message text must be a string")
        object.__setattr__(self, "mode", ComposeMode.from_value(self.mode))

    @classmethod
    def from_value(
        cls,
        value: object,
        *,
        mode: ComposeMode | str | None = None,
    ) -> MediationMessage:
        """Build a mediation message from a string or existing instance."""
        if isinstance(value, MediationMessage):
            if mode is None:
                return value
            return cls(text=value.text, mode=ComposeMode.from_value(mode))
        if isinstance(value, str):
            return cls(
                text=value,
                mode=ComposeMode.from_value(mode)
                if mode is not None
                else ComposeMode.APPEND,
            )
        raise ValueError("mediation message must be a string")

    def compose_with(
        self,
        source_text: str,
        mode: ComposeMode | str | None = None,
    ) -> str:
        """Combine the instruction with source artifact text using ComposeMode.

        Empty instruction leaves the source unchanged. Empty source leaves only
        the instruction. Neither empty yields both parts joined by a blank line
        in prepend or append order. Composition alone never submits a request.
        """
        if not isinstance(source_text, str):
            raise ValueError("source text must be a string")
        compose_mode = (
            ComposeMode.from_value(mode) if mode is not None else self.mode
        )
        instruction = self.text
        if not instruction:
            return source_text
        if not source_text:
            return instruction
        if compose_mode is ComposeMode.PREPEND:
            return f"{instruction}\n\n{source_text}"
        return f"{source_text}\n\n{instruction}"
