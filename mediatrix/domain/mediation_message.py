"""Practitioner one-off instruction combined with a source artifact."""

from __future__ import annotations

from dataclasses import dataclass

from mediatrix.domain.compose_mode import ComposeMode


@dataclass(frozen=True)
class MediationMessage:
    text: str
    mode: ComposeMode = ComposeMode.APPEND

    def __post_init__(self) -> None:
        if not isinstance(self.text, str):
            raise ValueError("mediation message text must be a string")
        object.__setattr__(self, "mode", ComposeMode.from_value(self.mode))

    @classmethod
    def from_value(
        cls, value: object, *, mode: ComposeMode | str | None = None,
    ) -> MediationMessage:
        if isinstance(value, MediationMessage):
            if mode is None:
                return value
            return cls(text=value.text, mode=ComposeMode.from_value(mode))
        if isinstance(value, str):
            return cls(text=value, mode=ComposeMode.from_value(mode) if mode is not None else ComposeMode.APPEND)
        raise ValueError("mediation message must be a string")

    def compose_with(self, source_text: str, mode: ComposeMode | str | None = None) -> str:
        if not isinstance(source_text, str):
            raise ValueError("source text must be a string")
        compose_mode = ComposeMode.from_value(mode) if mode is not None else self.mode
        if not self.text:
            return source_text
        if not source_text:
            return self.text
        if compose_mode is ComposeMode.PREPEND:
            return f"{self.text}\n\n{source_text}"
        return f"{source_text}\n\n{self.text}"
