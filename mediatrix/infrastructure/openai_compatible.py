"""OpenAI-compatible Chat Completions HTTP transport (stdlib).

Wire format (documented cloud API used by LlmClient and LocalModelClient):

POST {base_url}/chat/completions
Content-Type: application/json
Authorization: Bearer <api_key>   # omitted when no key is configured

Request JSON body (prepared request):
  {
    "model": "<model id>",
    "messages": [{"role": "system"|"user"|"assistant", "content": "..."}, ...],
    "stream": true|false,
    ...optional generation params (temperature, max_tokens, top_p, ...)
  }

Non-stream response:
  choices[0].message.content → completed assistant text

Stream response (text/event-stream):
  SSE lines ``data: <json>`` where choices[0].delta.content carries text
  deltas; a final ``data: [DONE]`` ends the stream.
"""

from __future__ import annotations

import json
import socket
from collections.abc import Iterator, Mapping, MutableMapping
from dataclasses import dataclass, field
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

CHAT_COMPLETIONS_PATH = "/chat/completions"
DEFAULT_TIMEOUT_SECONDS = 60.0
_REDACTED = "***"


class ModelClientError(Exception):
    """Transport or API failure. Messages must never include credentials."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        cause: BaseException | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.__cause__ = cause


@dataclass(frozen=True)
class PreparedChatRequest:
    """Prepared Chat Completions request body fields."""

    model: str
    messages: tuple[Mapping[str, Any], ...]
    stream: bool = False
    parameters: Mapping[str, Any] = field(default_factory=dict)

    def to_payload(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [dict(message) for message in self.messages],
            "stream": self.stream,
        }
        for key, value in self.parameters.items():
            if key in {"model", "messages", "stream"}:
                continue
            if value is not None:
                payload[key] = value
        return payload

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> PreparedChatRequest:
        model = data.get("model")
        messages = data.get("messages")
        if not isinstance(model, str) or not model.strip():
            raise ModelClientError("Prepared request requires a non-empty model.")
        if not isinstance(messages, list) or not messages:
            raise ModelClientError("Prepared request requires a non-empty messages list.")
        normalized: list[Mapping[str, Any]] = []
        for item in messages:
            if not isinstance(item, Mapping):
                raise ModelClientError("Each message must be a mapping.")
            normalized.append(dict(item))
        parameters = {
            key: value
            for key, value in data.items()
            if key not in {"model", "messages", "stream"}
        }
        return cls(
            model=model,
            messages=tuple(normalized),
            stream=bool(data.get("stream", False)),
            parameters=parameters,
        )


@dataclass(frozen=True)
class ChatCompletionResult:
    """Completed assistant message from a non-streaming response."""

    content: str
    finish_reason: str | None = None
    raw: Mapping[str, Any] | None = None
    tool_calls: tuple[Mapping[str, Any], ...] = ()


@dataclass(frozen=True)
class StreamChunk:
    """One decoded SSE delta from a streaming Chat Completions response."""

    content_delta: str
    raw_event: str
    done: bool = False
    finish_reason: str | None = None


def chat_completions_url(base_url: str) -> str:
    root = base_url.rstrip("/")
    if root.endswith(CHAT_COMPLETIONS_PATH):
        return root
    return root + CHAT_COMPLETIONS_PATH


def redact_secrets(text: str, secrets: list[str]) -> str:
    redacted = text
    for secret in secrets:
        if secret:
            redacted = redacted.replace(secret, _REDACTED)
    return redacted


def extract_message_content(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, Mapping):
                text = item.get("text")
                if isinstance(text, str):
                    parts.append(text)
        return "".join(parts)
    return ""


def parse_completion_payload(body: Mapping[str, Any]) -> ChatCompletionResult:
    choices = body.get("choices")
    if not isinstance(choices, list) or not choices:
        raise ModelClientError("Chat Completions response missing choices.")
    first = choices[0]
    if not isinstance(first, Mapping):
        raise ModelClientError("Chat Completions choice has unexpected shape.")
    message = first.get("message")
    if not isinstance(message, Mapping):
        raise ModelClientError("Chat Completions response missing message.")
    content = extract_message_content(message.get("content"))
    finish = first.get("finish_reason")
    finish_reason = finish if isinstance(finish, str) else None
    raw_calls = message.get("tool_calls")
    tool_calls: list[Mapping[str, Any]] = []
    if isinstance(raw_calls, list):
        for item in raw_calls:
            if isinstance(item, Mapping):
                tool_calls.append(dict(item))
    return ChatCompletionResult(
        content=content,
        finish_reason=finish_reason,
        raw=dict(body),
        tool_calls=tuple(tool_calls),
    )


def parse_stream_data_payload(data: str) -> StreamChunk:
    if data.strip() == "[DONE]":
        return StreamChunk(content_delta="", raw_event=data, done=True)
    try:
        payload = json.loads(data)
    except json.JSONDecodeError as exc:
        raise ModelClientError("Malformed SSE JSON in stream.") from exc
    if not isinstance(payload, Mapping):
        raise ModelClientError("Stream event JSON must be an object.")
    choices = payload.get("choices")
    delta_text = ""
    finish_reason: str | None = None
    if isinstance(choices, list) and choices:
        first = choices[0]
        if isinstance(first, Mapping):
            delta = first.get("delta")
            if isinstance(delta, Mapping):
                delta_text = extract_message_content(delta.get("content"))
            finish = first.get("finish_reason")
            if isinstance(finish, str):
                finish_reason = finish
    return StreamChunk(
        content_delta=delta_text,
        raw_event=data,
        done=False,
        finish_reason=finish_reason,
    )


class OpenAICompatibleTransport:
    """stdlib HTTP client for OpenAI-compatible Chat Completions endpoints."""

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str | None = None,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
    ) -> None:
        if not base_url or not str(base_url).strip():
            raise ModelClientError("base_url is required.")
        self._base_url = str(base_url).rstrip("/")
        self._api_key = api_key or None
        self._timeout = float(timeout)

    @property
    def base_url(self) -> str:
        return self._base_url

    @property
    def timeout(self) -> float:
        return self._timeout

    @property
    def has_api_key(self) -> bool:
        return self._api_key is not None

    def _secrets(self) -> list[str]:
        return [self._api_key] if self._api_key else []

    def _safe_message(self, message: str) -> str:
        return redact_secrets(message, self._secrets())

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        return headers

    def _adapt_payload(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Provider-specific request tweaks for OpenAI Chat Completions."""
        adapted = dict(payload)
        host = (urlparse(self._base_url).hostname or "").lower()
        if not host.endswith("openai.com"):
            return adapted
        # Newer OpenAI models reject max_tokens; they want max_completion_tokens.
        if "max_tokens" in adapted:
            if "max_completion_tokens" not in adapted:
                adapted["max_completion_tokens"] = adapted.pop("max_tokens")
            else:
                adapted.pop("max_tokens", None)
        # Function tools on Chat Completions require reasoning_effort=none
        # for reasoning models (e.g. gpt-6-luna).
        if adapted.get("tools") and "reasoning_effort" not in adapted:
            adapted["reasoning_effort"] = "none"
        return adapted

    def _build_request(
        self, prepared: PreparedChatRequest, *, stream: bool
    ) -> tuple[Request, dict[str, Any]]:
        payload = self._adapt_payload(prepared.to_payload())
        payload["stream"] = stream
        body = json.dumps(payload).encode("utf-8")
        request = Request(
            chat_completions_url(self._base_url),
            data=body,
            headers=self._headers(),
            method="POST",
        )
        return request, payload

    def complete(
        self, prepared: PreparedChatRequest | Mapping[str, Any]
    ) -> ChatCompletionResult:
        request_obj = (
            prepared
            if isinstance(prepared, PreparedChatRequest)
            else PreparedChatRequest.from_mapping(prepared)
        )
        http_request, _ = self._build_request(request_obj, stream=False)
        try:
            with urlopen(http_request, timeout=self._timeout) as response:
                status = getattr(response, "status", None) or response.getcode()
                raw = response.read()
        except HTTPError as exc:
            raise self._http_error(exc) from exc
        except URLError as exc:
            raise self._url_error(exc) from exc
        except TimeoutError as exc:
            raise ModelClientError("Request timed out.", cause=exc) from exc
        except OSError as exc:
            raise ModelClientError(
                self._safe_message(f"Request failed: {exc}"), cause=exc
            ) from exc

        if status is not None and int(status) >= 400:
            raise ModelClientError(
                f"Chat Completions HTTP {status}.",
                status_code=int(status),
            )
        try:
            body = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ModelClientError("Chat Completions response is not valid JSON.") from exc
        if not isinstance(body, MutableMapping):
            raise ModelClientError("Chat Completions response must be a JSON object.")
        return parse_completion_payload(body)

    def stream(
        self, prepared: PreparedChatRequest | Mapping[str, Any]
    ) -> Iterator[StreamChunk]:
        request_obj = (
            prepared
            if isinstance(prepared, PreparedChatRequest)
            else PreparedChatRequest.from_mapping(prepared)
        )
        http_request, _ = self._build_request(request_obj, stream=True)
        http_request.add_header("Accept", "text/event-stream")
        try:
            response = urlopen(http_request, timeout=self._timeout)
        except HTTPError as exc:
            raise self._http_error(exc) from exc
        except URLError as exc:
            raise self._url_error(exc) from exc
        except TimeoutError as exc:
            raise ModelClientError("Request timed out.", cause=exc) from exc
        except OSError as exc:
            raise ModelClientError(
                self._safe_message(f"Request failed: {exc}"), cause=exc
            ) from exc

        status = getattr(response, "status", None) or response.getcode()
        if status is not None and int(status) >= 400:
            response.close()
            raise ModelClientError(
                f"Chat Completions HTTP {status}.",
                status_code=int(status),
            )

        finished = False
        try:
            while True:
                try:
                    line_bytes = response.readline()
                except (TimeoutError, socket.timeout) as exc:
                    raise ModelClientError(
                        "Stream timed out while reading.", cause=exc
                    ) from exc
                except OSError as exc:
                    raise ModelClientError(
                        "Stream interrupted while reading.", cause=exc
                    ) from exc
                if not line_bytes:
                    if not finished:
                        raise ModelClientError("Stream interrupted before completion.")
                    break
                line = line_bytes.decode("utf-8", errors="replace").rstrip("\r\n")
                if not line or line.startswith(":"):
                    continue
                if not line.startswith("data:"):
                    continue
                data = line[5:].lstrip()
                chunk = parse_stream_data_payload(data)
                if chunk.done:
                    finished = True
                yield chunk
                if chunk.done:
                    break
        finally:
            response.close()

    def _http_error(self, exc: HTTPError) -> ModelClientError:
        detail = ""
        try:
            detail = exc.read().decode("utf-8", errors="replace")[:300]
        except OSError:
            detail = ""
        detail = self._safe_message(detail)
        message = f"Chat Completions HTTP {exc.code}."
        if detail:
            message = f"{message} {detail}"
        return ModelClientError(message, status_code=int(exc.code), cause=exc)

    def _url_error(self, exc: URLError) -> ModelClientError:
        reason = exc.reason
        if isinstance(reason, socket.timeout) or isinstance(reason, TimeoutError):
            return ModelClientError("Request timed out.", cause=exc)
        text = self._safe_message(str(reason))
        return ModelClientError(f"Request failed: {text}", cause=exc)

    def __repr__(self) -> str:
        key_state = "set" if self._api_key else "unset"
        return (
            f"{type(self).__name__}(base_url={self._base_url!r}, "
            f"api_key={key_state}, timeout={self._timeout!r})"
        )
