"""Resolve OpenAI-compatible clients from Settings provider + app-dir secrets."""

from __future__ import annotations

import os
from collections.abc import Sequence
from pathlib import Path

from mediatrix.domain.llm_provider import LlmProvider
from mediatrix.infrastructure.llm_client import LlmClient
from mediatrix.infrastructure.openai_compatible import PreparedChatRequest
from mediatrix.infrastructure.stream_buffer import StreamEvent
from mediatrix.paths import ensure_app_dir, get_app_dir

PROVIDER_BASE_URLS: dict[LlmProvider, str] = {
    LlmProvider.OPENAI: "https://api.openai.com/v1",
    LlmProvider.XAI: "https://api.x.ai/v1",
    LlmProvider.ANTHROPIC: "https://api.anthropic.com/v1",
}

PROVIDER_API_KEY_ENV: dict[LlmProvider, tuple[str, ...]] = {
    LlmProvider.OPENAI: ("OPENAI_API_KEY", "API_KEY"),
    LlmProvider.XAI: ("XAI_API_KEY", "API_KEY"),
    LlmProvider.ANTHROPIC: ("ANTHROPIC_API_KEY", "API_KEY"),
    # Cursor Agent uses local CLI auth (agent login / CURSOR_API_KEY), not HTTP.
    LlmProvider.CURSOR: ("CURSOR_API_KEY", "API_KEY"),
}


def load_app_env(*, app_directory: Path | None = None) -> None:
    """Load secrets from the app-dir ``.env`` into the process environment."""
    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    root = app_directory if app_directory is not None else get_app_dir()
    env_path = root / ".env"
    if env_path.is_file():
        load_dotenv(env_path, override=False)


def api_key_for_provider(provider: LlmProvider | str) -> str | None:
    """Return the first configured API key env var for the provider."""
    resolved = LlmProvider.from_value(provider)
    for name in PROVIDER_API_KEY_ENV[resolved]:
        value = os.environ.get(name, "").strip()
        if value:
            return value
    return None


def base_url_for_provider(provider: LlmProvider | str) -> str:
    resolved = LlmProvider.from_value(provider)
    if resolved.uses_vendor_cli:
        raise ValueError(f"{resolved.label} provider has no HTTP base URL")
    return PROVIDER_BASE_URLS[resolved]


def llm_client_for_provider(
    provider: LlmProvider | str,
    *,
    timeout: float = 120.0,
) -> LlmClient:
    """Build an ``LlmClient`` aimed at the selected provider."""
    load_app_env()
    resolved = LlmProvider.from_value(provider)
    if resolved.uses_vendor_cli:
        raise RuntimeError(
            "Cursor provider uses the local agent CLI, not HTTP Chat Completions. "
            "Set Harness to None or Vendor and Send through the Cursor Agent path."
        )
    api_key = api_key_for_provider(resolved)
    if not api_key:
        names = " or ".join(PROVIDER_API_KEY_ENV[resolved])
        raise RuntimeError(
            f"No API key configured for {resolved.label}. "
            f"Set {names} in {ensure_app_dir() / '.env'}."
        )
    return LlmClient(
        base_url=base_url_for_provider(resolved),
        api_key=api_key,
        timeout=timeout,
    )


def stream_events_from_client(
    client: LlmClient,
    prepared: PreparedChatRequest,
) -> list[StreamEvent]:
    """Convert Chat Completions SSE chunks into workspace stream events."""
    events: list[StreamEvent] = []
    finished = False
    for chunk in client.stream(prepared):
        if chunk.content_delta:
            events.append(
                StreamEvent.answer(chunk.content_delta, raw=chunk.raw_event)
            )
        elif chunk.done:
            events.append(StreamEvent.done(raw=chunk.raw_event or "[DONE]"))
            finished = True
        elif chunk.raw_event:
            events.append(StreamEvent.raw_event(chunk.raw_event))
    if not finished:
        events.append(StreamEvent.done())
    return events


def provider_stream_caller(provider: LlmProvider | str):
    """Return an async stream caller bound to one provider."""

    resolved = LlmProvider.from_value(provider)
    if resolved.uses_vendor_cli:
        raise RuntimeError(
            "Cursor provider cannot use the HTTP stream caller; "
            "Send uses the local agent CLI instead."
        )

    async def _call(prepared: PreparedChatRequest) -> Sequence[StreamEvent]:
        client = llm_client_for_provider(resolved)
        return stream_events_from_client(client, prepared)

    return _call
