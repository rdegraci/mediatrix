"""OpenAI-compatible LLM HTTP transport (stdlib).

OpenAI (api.openai.com):
  POST {base_url}/responses  — Responses API

Other OpenAI-compatible hosts (xAI, local, …):
  POST {base_url}/chat/completions

Internal callers still use PreparedChatRequest / ChatCompletionResult;
OpenAI conversion happens at this boundary.
"""

from __future__ import annotations

import json
import socket
from collections.abc import Iterator, Mapping, MutableMapping, Sequence
from dataclasses import dataclass, field
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

CHAT_COMPLETIONS_PATH = "/chat/completions"
RESPONSES_PATH = "/responses"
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
    """Prepared chat request body fields (Chat Completions-shaped)."""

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
    """Completed assistant message (normalized from Completions or Responses)."""

    content: str
    finish_reason: str | None = None
    raw: Mapping[str, Any] | None = None
    tool_calls: tuple[Mapping[str, Any], ...] = ()


@dataclass(frozen=True)
class StreamChunk:
    """One decoded SSE delta from a streaming response."""

    content_delta: str
    raw_event: str
    done: bool = False
    finish_reason: str | None = None


def host_is_openai(base_url: str) -> bool:
    host = (urlparse(base_url).hostname or "").lower()
    return host.endswith("openai.com")


def chat_completions_url(base_url: str) -> str:
    root = base_url.rstrip("/")
    if root.endswith(CHAT_COMPLETIONS_PATH):
        return root
    return root + CHAT_COMPLETIONS_PATH


def responses_url(base_url: str) -> str:
    root = base_url.rstrip("/")
    if root.endswith(RESPONSES_PATH):
        return root
    if root.endswith(CHAT_COMPLETIONS_PATH):
        root = root[: -len(CHAT_COMPLETIONS_PATH)]
    return root.rstrip("/") + RESPONSES_PATH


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


def tools_to_responses_format(tools: Any) -> list[dict[str, Any]]:
    """Convert Chat Completions nested tools to Responses flat tools."""
    if not isinstance(tools, list):
        return []
    converted: list[dict[str, Any]] = []
    for tool in tools:
        if not isinstance(tool, Mapping):
            continue
        if tool.get("type") == "function" and isinstance(tool.get("function"), Mapping):
            function = tool["function"]
            entry: dict[str, Any] = {
                "type": "function",
                "name": function.get("name"),
                "parameters": function.get("parameters") or {"type": "object", "properties": {}},
            }
            description = function.get("description")
            if isinstance(description, str) and description.strip():
                entry["description"] = description
            converted.append(entry)
        else:
            converted.append(dict(tool))
    return converted


def chat_messages_to_responses_input(
    messages: Sequence[Mapping[str, Any]],
) -> tuple[str | None, list[dict[str, Any]]]:
    """Split Chat Completions messages into Responses instructions + input items."""
    instruction_parts: list[str] = []
    input_items: list[dict[str, Any]] = []
    for message in messages:
        role = str(message.get("role", ""))
        content = message.get("content", "")
        content_text = content if isinstance(content, str) else extract_message_content(content)
        if role in {"system", "developer"}:
            if content_text.strip():
                instruction_parts.append(content_text)
            continue
        if role == "user":
            input_items.append({"role": "user", "content": content_text})
            continue
        if role == "assistant":
            tool_calls = message.get("tool_calls")
            if content_text:
                input_items.append({"role": "assistant", "content": content_text})
            if isinstance(tool_calls, list):
                for call in tool_calls:
                    if not isinstance(call, Mapping):
                        continue
                    function = call.get("function")
                    function_map = function if isinstance(function, Mapping) else {}
                    call_id = str(call.get("id") or call.get("call_id") or "")
                    input_items.append(
                        {
                            "type": "function_call",
                            "call_id": call_id,
                            "name": str(function_map.get("name") or ""),
                            "arguments": str(function_map.get("arguments") or "{}"),
                        }
                    )
            continue
        if role == "tool":
            output = content_text
            input_items.append(
                {
                    "type": "function_call_output",
                    "call_id": str(message.get("tool_call_id") or ""),
                    "output": output,
                }
            )
            continue
    instructions = "\n\n".join(instruction_parts) if instruction_parts else None
    return instructions, input_items


def prepared_to_responses_payload(
    prepared: PreparedChatRequest, *, stream: bool
) -> dict[str, Any]:
    """Build a Responses API request body from a PreparedChatRequest."""
    instructions, input_items = chat_messages_to_responses_input(prepared.messages)
    payload: dict[str, Any] = {
        "model": prepared.model,
        "input": input_items,
        "stream": stream,
    }
    if instructions:
        payload["instructions"] = instructions

    parameters = dict(prepared.parameters)
    tools = parameters.pop("tools", None)
    if tools is not None:
        payload["tools"] = tools_to_responses_format(tools)
    tool_choice = parameters.pop("tool_choice", None)
    if tool_choice is not None:
        payload["tool_choice"] = tool_choice

    max_output = parameters.pop("max_output_tokens", None)
    if max_output is None:
        max_output = parameters.pop("max_completion_tokens", None)
    if max_output is None:
        max_output = parameters.pop("max_tokens", None)
    else:
        parameters.pop("max_completion_tokens", None)
        parameters.pop("max_tokens", None)
    if max_output is not None:
        payload["max_output_tokens"] = max_output
    parameters.pop("max_tokens", None)
    parameters.pop("max_completion_tokens", None)
    # Chat Completions-only workaround; not used on Responses.
    parameters.pop("reasoning_effort", None)
    # Reasoning models on Responses (e.g. gpt-6-luna) reject sampling knobs.
    parameters.pop("temperature", None)
    parameters.pop("top_p", None)

    for key, value in parameters.items():
        if key in {"model", "messages", "input", "instructions", "stream"}:
            continue
        if value is not None:
            payload[key] = value
    return payload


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


def parse_responses_payload(body: Mapping[str, Any]) -> ChatCompletionResult:
    """Normalize a Responses API JSON body into ChatCompletionResult."""
    text_parts: list[str] = []
    tool_calls: list[Mapping[str, Any]] = []
    output = body.get("output")
    if isinstance(output, list):
        for item in output:
            if not isinstance(item, Mapping):
                continue
            item_type = item.get("type")
            if item_type == "message":
                content = item.get("content")
                if isinstance(content, list):
                    for part in content:
                        if not isinstance(part, Mapping):
                            continue
                        if part.get("type") in {"output_text", "text"}:
                            text = part.get("text")
                            if isinstance(text, str):
                                text_parts.append(text)
                elif isinstance(content, str):
                    text_parts.append(content)
            elif item_type == "function_call":
                call_id = str(item.get("call_id") or item.get("id") or "")
                tool_calls.append(
                    {
                        "id": call_id,
                        "type": "function",
                        "function": {
                            "name": str(item.get("name") or ""),
                            "arguments": str(item.get("arguments") or "{}"),
                        },
                    }
                )
    output_text = body.get("output_text")
    if isinstance(output_text, str) and output_text:
        content = output_text
    else:
        content = "".join(text_parts)
    status = body.get("status")
    finish_reason = "tool_calls" if tool_calls else ("stop" if status in {None, "completed"} else str(status))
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


def parse_responses_stream_event(data: str) -> StreamChunk | None:
    """Parse one Responses SSE `data:` payload into a StreamChunk.

    Returns None for events that should be ignored by text streaming.
    """
    if data.strip() == "[DONE]":
        return StreamChunk(content_delta="", raw_event=data, done=True)
    try:
        payload = json.loads(data)
    except json.JSONDecodeError as exc:
        raise ModelClientError("Malformed SSE JSON in stream.") from exc
    if not isinstance(payload, Mapping):
        raise ModelClientError("Stream event JSON must be an object.")

    event_type = payload.get("type")
    if event_type == "response.output_text.delta":
        delta = payload.get("delta")
        text = delta if isinstance(delta, str) else ""
        return StreamChunk(content_delta=text, raw_event=data, done=False)
    if event_type in {"response.completed", "response.incomplete", "response.failed"}:
        return StreamChunk(content_delta="", raw_event=data, done=True)
    # Some gateways nest the event type differently; ignore unknown events.
    return None


class OpenAICompatibleTransport:
    """stdlib HTTP client for Chat Completions or OpenAI Responses."""

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str | None = None,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
        use_responses: bool | None = None,
    ) -> None:
        if not base_url or not str(base_url).strip():
            raise ModelClientError("base_url is required.")
        self._base_url = str(base_url).rstrip("/")
        self._api_key = api_key or None
        self._timeout = float(timeout)
        if use_responses is None:
            self._use_responses = host_is_openai(self._base_url)
        else:
            self._use_responses = bool(use_responses)

    @property
    def base_url(self) -> str:
        return self._base_url

    @property
    def timeout(self) -> float:
        return self._timeout

    @property
    def has_api_key(self) -> bool:
        return self._api_key is not None

    @property
    def uses_responses_api(self) -> bool:
        return self._use_responses

    def _secrets(self) -> list[str]:
        return [self._api_key] if self._api_key else []

    def _safe_message(self, message: str) -> str:
        return redact_secrets(message, self._secrets())

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        return headers

    def _api_label(self) -> str:
        return "Responses" if self._use_responses else "Chat Completions"

    def _adapt_chat_completions_payload(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Tweaks for non-Responses OpenAI-compatible Chat Completions hosts."""
        return dict(payload)

    def _build_request(
        self, prepared: PreparedChatRequest, *, stream: bool
    ) -> tuple[Request, dict[str, Any]]:
        if self._use_responses:
            payload = prepared_to_responses_payload(prepared, stream=stream)
            url = responses_url(self._base_url)
        else:
            payload = self._adapt_chat_completions_payload(prepared.to_payload())
            payload["stream"] = stream
            url = chat_completions_url(self._base_url)
        body = json.dumps(payload).encode("utf-8")
        request = Request(
            url,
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
                f"{self._api_label()} HTTP {status}.",
                status_code=int(status),
            )
        try:
            body = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ModelClientError(
                f"{self._api_label()} response is not valid JSON."
            ) from exc
        if not isinstance(body, MutableMapping):
            raise ModelClientError(
                f"{self._api_label()} response must be a JSON object."
            )
        if self._use_responses:
            return parse_responses_payload(body)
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
                f"{self._api_label()} HTTP {status}.",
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
                if self._use_responses:
                    chunk = parse_responses_stream_event(data)
                    if chunk is None:
                        continue
                else:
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
        message = f"{self._api_label()} HTTP {exc.code}."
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
        style = "responses" if self._use_responses else "chat_completions"
        return (
            f"{type(self).__name__}(base_url={self._base_url!r}, "
            f"api_key={key_state}, timeout={self._timeout!r}, style={style!r})"
        )
