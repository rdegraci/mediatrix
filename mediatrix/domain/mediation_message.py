"""Practitioner one-off instruction combined with a source artifact."""

from __future__ import annotations

from dataclasses import dataclass

from mediatrix.domain.compose_mode import ComposeMode


@dataclass(frozen=True)
class MediationMessage:
    """One-off instruction and the rule for combining it with source text."""

    text: str

    def __post_init__(self) -> None:
        if not isinstance(self.text, str):
            raise ValueError("mediation message text must be a string")

    @classmethod
    def from_value(cls, value: object) -> MediationMessage:
        """Build a mediation message from a string or existing instance."""
        if isinstance(value, MediationMessage):
            return value
        if isinstance(value, str):
            return cls(text=value)
        raise ValueError("mediation message must be a string")

    def compose_with(self, source_text: str, mode: ComposeMode | str) -> str:
        """Combine the instruction with source artifact text using ComposeMode."""
        if not isinstance(source_text, str):
            raise ValueError("source text must be a string")
        compose_mode = ComposeMode.from_value(mode)
        instruction = self.text
        if not instruction:
            return source_text
        if not source_text:
            return instruction
        if compose_mode is ComposeMode.PREPEND:
            return f"{instruction}\n\n{source_text}"
        return f"{source_text}\n\n{instruction}"
