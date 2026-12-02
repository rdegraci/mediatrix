"""HTTP client for optional local or private OpenAI-compatible model endpoints."""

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

__all__ = [
    "ChatCompletionResult",
    "LocalModelClient",
    "ModelClientError",
    "PreparedChatRequest",
    "StreamChunk",
]


class LocalModelClient:
    """Submit prepared Chat Completions requests to a local/private endpoint."""

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str | None = None,
        timeout: float = 60.0,
    ) -> None:
        self._transport = OpenAICompatibleTransport(
            base_url=base_url,
            api_key=api_key,
            timeout=timeout,
            use_responses=False,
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
        return (
            f"LocalModelClient(base_url={self.base_url!r}, "
            f"api_key={'set' if self.has_api_key else 'unset'}, "
            f"timeout={self.timeout!r})"
        )
