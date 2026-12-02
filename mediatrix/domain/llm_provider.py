"""Cloud LLM provider identity for per-side Settings."""

from __future__ import annotations

from enum import Enum


class LlmProvider(str, Enum):
    """Supported providers for per-side Settings."""

    OPENAI = "openai"
    XAI = "xai"
    ANTHROPIC = "anthropic"
    CURSOR = "cursor"

    @classmethod
    def from_value(cls, value: object) -> LlmProvider:
        """Parse a provider from a string or enum value."""
        if isinstance(value, LlmProvider):
            return value
        if isinstance(value, str):
            normalized = value.strip().lower()
            try:
                return cls(normalized)
            except ValueError as exc:
                raise ValueError(
                    f"Invalid LLM provider {value!r}; expected "
                    "'openai', 'xai', 'anthropic', or 'cursor'"
                ) from exc
        raise ValueError(
            f"Invalid LLM provider {value!r}; expected "
            "'openai', 'xai', 'anthropic', or 'cursor'"
        )

    @property
    def label(self) -> str:
        return {
            LlmProvider.OPENAI: "OpenAI",
            LlmProvider.XAI: "xAI",
            LlmProvider.ANTHROPIC: "Anthropic",
            LlmProvider.CURSOR: "Cursor",
        }[self]

    @property
    def uses_vendor_cli(self) -> bool:
        """Return True when this provider is a local coding CLI, not HTTP."""
        return self is LlmProvider.CURSOR
