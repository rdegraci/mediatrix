"""Provider dropdown → base URL / env key resolution."""

from __future__ import annotations

import pytest

from mediatrix.domain.llm_provider import LlmProvider
from mediatrix.infrastructure.provider_clients import (
    api_key_for_provider,
    base_url_for_provider,
    llm_client_for_provider,
)


def test_provider_base_urls() -> None:
    assert base_url_for_provider("openai") == "https://api.openai.com/v1"
    assert base_url_for_provider(LlmProvider.XAI) == "https://api.x.ai/v1"
    assert base_url_for_provider("anthropic") == "https://api.anthropic.com/v1"


def test_api_key_prefers_provider_specific_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "sk-openai")
    monkeypatch.setenv("XAI_API_KEY", "sk-xai")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-anthropic")
    monkeypatch.setenv("API_KEY", "sk-fallback")
    assert api_key_for_provider("openai") == "sk-openai"
    assert api_key_for_provider("xai") == "sk-xai"
    assert api_key_for_provider("anthropic") == "sk-anthropic"


def test_api_key_falls_back_to_generic(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setenv("API_KEY", "sk-fallback")
    assert api_key_for_provider("openai") == "sk-fallback"


def test_llm_client_requires_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("API_KEY", raising=False)
    # Avoid reloading keys from the app-dir .env during this assertion.
    monkeypatch.setattr(
        "mediatrix.infrastructure.provider_clients.load_app_env",
        lambda **_kwargs: None,
    )
    with pytest.raises(RuntimeError, match="No API key"):
        llm_client_for_provider("openai")


def test_llm_client_for_xai(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("XAI_API_KEY", "sk-xai")
    client = llm_client_for_provider("xai")
    assert client.base_url == "https://api.x.ai/v1"
    assert client.has_api_key


def test_cursor_provider_is_cli_not_http() -> None:
    assert LlmProvider.CURSOR.label == "Cursor"
    assert LlmProvider.CURSOR.uses_vendor_cli is True
    with pytest.raises(ValueError, match="no HTTP base URL"):
        base_url_for_provider("cursor")
    with pytest.raises(RuntimeError, match="agent CLI"):
        llm_client_for_provider("cursor")
