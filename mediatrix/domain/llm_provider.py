"""Cloud LLM provider identity for per-side Settings."""

from __future__ import annotations

from enum import Enum


class LlmProvider(str, Enum):
    """Supported cloud providers (OpenAI-compatible Chat Completions)."""

    OPENAI = "openai"
    XAI = "xai"
    ANTHROPIC = "anthropic"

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
                    "'openai', 'xai', or 'anthropic'"
                ) from exc
        raise ValueError(
            f"Invalid LLM provider {value!r}; expected "
            "'openai', 'xai', or 'anthropic'"
        )

    @property
    def label(self) -> str:
        return {
            LlmProvider.OPENAI: "OpenAI",
            LlmProvider.XAI: "xAI",
            LlmProvider.ANTHROPIC: "Anthropic",
        }[self]
