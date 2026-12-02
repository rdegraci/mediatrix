"""HTTP client for cloud LLM APIs (OpenAI-compatible Chat Completions)."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from typing import Any

from mediatrix.infrastructure.openai_compatible import (
    ChatCompletionResult,
    ModelClientError,
    OpenAICompatibleTransport,
    PreparedChatRequest,
    StreamChunk,
)

DEFAULT_CLOUD_BASE_URL = "https://api.openai.com/v1"

__all__ = [
    "ChatCompletionResult",
    "DEFAULT_CLOUD_BASE_URL",
    "LlmClient",
    "ModelClientError",
    "PreparedChatRequest",
    "StreamChunk",
]


class LlmClient:
    """Submit prepared Chat Completions requests to a cloud LLM API."""

    def __init__(
        self,
        *,
        base_url: str = DEFAULT_CLOUD_BASE_URL,
        api_key: str | None = None,
        timeout: float = 60.0,
        use_responses: bool | None = None,
    ) -> None:
        self._transport = OpenAICompatibleTransport(
            base_url=base_url,
            api_key=api_key,
            timeout=timeout,
            use_responses=use_responses,
        )

    @property
    def base_url(self) -> str:
        return self._transport.base_url

    @property
    def timeout(self) -> float:
        return self._transport.timeout

    @property
    def has_api_key(self) -> bool:
        return self._transport.has_api_key

    def complete(
        self, prepared: PreparedChatRequest | Mapping[str, Any]
    ) -> ChatCompletionResult:
        """POST a non-streaming prepared request and return the completed message."""
        return self._transport.complete(prepared)

    def stream(
        self, prepared: PreparedChatRequest | Mapping[str, Any]
    ) -> Iterator[StreamChunk]:
        """POST a streaming prepared request and yield SSE deltas until done."""
        return self._transport.stream(prepared)

    def __repr__(self) -> str:
        return f"LlmClient(base_url={self.base_url!r}, api_key={'set' if self.has_api_key else 'unset'}, timeout={self.timeout!r})"
