"""Local HTTP fixture tests for LlmClient and LocalModelClient."""

from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest

from mediatrix.infrastructure.llm_client import LlmClient
from mediatrix.infrastructure.local_model_client import LocalModelClient
from mediatrix.infrastructure.openai_compatible import (
    ModelClientError,
    PreparedChatRequest,
)

SECRET = "sk-test-secret-do-not-leak"


class _RecordingHandler(BaseHTTPRequestHandler):
    """Configurable fixture handler; class attrs set per test."""

    mode: str = "complete"
    status: int = 200
    seen: list[dict[str, Any]] = []
    stream_chunks: list[str] = []
    drop_stream_early: bool = False

    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length)
        type(self).seen.append(
            {
                "path": self.path,
                "authorization": self.headers.get("Authorization"),
                "accept": self.headers.get("Accept"),
                "content_type": self.headers.get("Content-Type"),
                "body": body.decode("utf-8"),
            }
        )

        if self.status >= 400:
            payload = json.dumps({"error": {"message": "boom", "type": "api"}}).encode(
                "utf-8"
            )
            self.send_response(self.status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            return

        if self.mode == "complete":
            if self.path.endswith("/responses"):
                payload = json.dumps(
                    {
                        "id": "resp_test",
                        "status": "completed",
                        "output_text": "final answer",
                        "output": [
                            {
                                "type": "message",
                                "role": "assistant",
                                "content": [
                                    {"type": "output_text", "text": "final answer"}
                                ],
                            }
                        ],
                    }
                ).encode("utf-8")
            else:
                payload = json.dumps(
                    {
                        "choices": [
                            {
                                "message": {
                                    "role": "assistant",
                                    "content": "final answer",
                                },
                                "finish_reason": "stop",
                            }
                        ]
                    }
                ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            return

        if self.mode == "complete_tools":
            payload = json.dumps(
                {
                    "id": "resp_tools",
                    "status": "completed",
                    "output": [
                        {
                            "type": "function_call",
                            "call_id": "call_1",
                            "name": "echo",
                            "arguments": '{"text":"hi"}',
                        }
                    ],
                }
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            return

        if self.mode == "stream":
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            if self.path.endswith("/responses"):
                chunks = self.stream_chunks or [
                    'data: {"type":"response.output_text.delta","delta":"Hel"}\n\n',
                    'data: {"type":"response.output_text.delta","delta":"lo"}\n\n',
                    'data: {"type":"response.completed"}\n\n',
                ]
            else:
                chunks = self.stream_chunks or [
                    'data: {"choices":[{"delta":{"content":"Hel"}}]}\n\n',
                    'data: {"choices":[{"delta":{"content":"lo"},"finish_reason":null}]}\n\n',
                    "data: [DONE]\n\n",
                ]
            for index, chunk in enumerate(chunks):
                if self.drop_stream_early and index == len(chunks) - 1:
                    break
                self.wfile.write(chunk.encode("utf-8"))
                self.wfile.flush()
            return

        self.send_response(500)
        self.end_headers()

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A003
        return


@pytest.fixture
def http_fixture():
    """Start a ThreadingHTTPServer with a recording handler; yield (base_url, handler)."""

    class Handler(_RecordingHandler):
        mode = "complete"
        status = 200
        seen: list[dict[str, Any]] = []
        stream_chunks: list[str] = []
        drop_stream_early = False

    Handler.seen = []
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address[:2]
    base_url = f"http://{host}:{port}/v1"
    try:
        yield base_url, Handler
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def _prepared(**overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "model": "gpt-test",
        "messages": [
            {"role": "system", "content": "Stay brief."},
            {"role": "user", "content": "Say hello."},
        ],
        "temperature": 0.2,
        "max_tokens": 64,
    }
    body.update(overrides)
    return body


def test_llm_client_complete_serializes_and_parses(http_fixture):
    base_url, handler = http_fixture
    handler.mode = "complete"
    client = LlmClient(base_url=base_url, api_key=SECRET, timeout=5.0)
    result = client.complete(_prepared())
    assert result.content == "final answer"
    assert result.finish_reason == "stop"
    assert len(handler.seen) == 1
    seen = handler.seen[0]
    assert seen["path"] == "/v1/chat/completions"
    assert seen["authorization"] == f"Bearer {SECRET}"
    assert seen["content_type"] == "application/json"
    payload = json.loads(seen["body"])
    assert payload["model"] == "gpt-test"
    assert payload["stream"] is False
    assert payload["temperature"] == 0.2
    assert payload["max_tokens"] == 64
    assert payload["messages"][1]["content"] == "Say hello."
    assert SECRET not in seen["body"]


def test_local_model_client_omits_auth_when_unconfigured(http_fixture):
    base_url, handler = http_fixture
    client = LocalModelClient(base_url=base_url, timeout=5.0)
    result = client.complete(_prepared())
    assert result.content == "final answer"
    assert handler.seen[0]["authorization"] is None


def test_local_model_client_sends_bearer_when_configured(http_fixture):
    base_url, handler = http_fixture
    client = LocalModelClient(base_url=base_url, api_key=SECRET, timeout=5.0)
    client.complete(_prepared())
    assert handler.seen[0]["authorization"] == f"Bearer {SECRET}"


def test_stream_yields_deltas_until_done(http_fixture):
    base_url, handler = http_fixture
    handler.mode = "stream"
    client = LlmClient(base_url=base_url, api_key=SECRET, timeout=5.0)
    chunks = list(client.stream(_prepared(stream=True)))
    text = "".join(chunk.content_delta for chunk in chunks if not chunk.done)
    assert text == "Hello"
    assert chunks[-1].done is True
    payload = json.loads(handler.seen[0]["body"])
    assert payload["stream"] is True


def test_non_success_status_raises_without_leaking_secret(http_fixture):
    base_url, handler = http_fixture
    handler.status = 401
    client = LlmClient(base_url=base_url, api_key=SECRET, timeout=5.0)
    with pytest.raises(ModelClientError) as exc_info:
        client.complete(_prepared())
    assert exc_info.value.status_code == 401
    assert SECRET not in str(exc_info.value)
    assert SECRET not in repr(client)


def test_stream_interruption_raises(http_fixture):
    base_url, handler = http_fixture
    handler.mode = "stream"
    handler.drop_stream_early = True
    client = LocalModelClient(base_url=base_url, timeout=5.0)
    with pytest.raises(ModelClientError, match="interrupted"):
        list(client.stream(_prepared()))


def test_unreachable_endpoint_raises_model_client_error():
    client = LlmClient(base_url="http://127.0.0.1:9/v1", api_key=SECRET, timeout=0.5)
    with pytest.raises(ModelClientError) as exc_info:
        client.complete(_prepared())
    assert SECRET not in str(exc_info.value)


def test_request_timeout_raises_without_leaking_secret():
    class SlowHandler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:  # noqa: N802
            time.sleep(2.0)
            self.send_response(200)
            self.end_headers()

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A003
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), SlowHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address[:2]
    try:
        client = LocalModelClient(
            base_url=f"http://{host}:{port}/v1",
            api_key=SECRET,
            timeout=0.2,
        )
        with pytest.raises(ModelClientError) as exc_info:
            client.complete(_prepared())
        assert SECRET not in str(exc_info.value)
        assert "timed out" in str(exc_info.value).lower() or "failed" in str(
            exc_info.value
        ).lower()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_prepared_chat_request_round_trip():
    prepared = PreparedChatRequest.from_mapping(_prepared(stream=True))
    payload = prepared.to_payload()
    assert payload["stream"] is True
    assert payload["model"] == "gpt-test"
    assert len(payload["messages"]) == 2


def test_openai_responses_request_shape_and_parse(http_fixture):
    from mediatrix.infrastructure.openai_compatible import (
        OpenAICompatibleTransport,
        PreparedChatRequest,
        parse_responses_payload,
        prepared_to_responses_payload,
        responses_url,
    )

    base_url, handler = http_fixture
    assert responses_url("https://api.openai.com/v1").endswith("/responses")

    prepared = PreparedChatRequest.from_mapping(
        _prepared(
            tools=[
                {
                    "type": "function",
                    "function": {
                        "name": "echo",
                        "description": "Echo text",
                        "parameters": {
                            "type": "object",
                            "properties": {"text": {"type": "string"}},
                            "required": ["text"],
                        },
                    },
                }
            ],
            tool_choice="auto",
        )
    )
    body = prepared_to_responses_payload(prepared, stream=False)
    assert body["model"] == "gpt-test"
    assert body["instructions"] == "Stay brief."
    assert body["input"] == [{"role": "user", "content": "Say hello."}]
    assert body["max_output_tokens"] == 64
    assert "max_tokens" not in body
    assert "temperature" not in body
    assert "top_p" not in body
    assert body["tools"][0]["name"] == "echo"
    assert "function" not in body["tools"][0]
    assert body["tool_choice"] == "auto"

    transport = OpenAICompatibleTransport(
        base_url=base_url,
        api_key=SECRET,
        timeout=5.0,
        use_responses=True,
    )
    result = transport.complete(prepared)
    assert result.content == "final answer"
    assert handler.seen[0]["path"] == "/v1/responses"
    sent = json.loads(handler.seen[0]["body"])
    assert sent["input"][0]["content"] == "Say hello."
    assert sent["max_output_tokens"] == 64

    parsed = parse_responses_payload(
        {
            "output": [
                {
                    "type": "function_call",
                    "call_id": "call_9",
                    "name": "list_dir",
                    "arguments": '{"path":"."}',
                }
            ]
        }
    )
    assert parsed.tool_calls[0]["id"] == "call_9"
    assert parsed.tool_calls[0]["function"]["name"] == "list_dir"


def test_openai_responses_tool_round_trip(http_fixture):
    from mediatrix.infrastructure.openai_compatible import OpenAICompatibleTransport

    base_url, handler = http_fixture
    handler.mode = "complete_tools"
    transport = OpenAICompatibleTransport(
        base_url=base_url,
        api_key=SECRET,
        timeout=5.0,
        use_responses=True,
    )
    result = transport.complete(_prepared())
    assert result.tool_calls[0]["function"]["name"] == "echo"
    assert result.finish_reason == "tool_calls"


def test_openai_responses_stream_deltas(http_fixture):
    from mediatrix.infrastructure.openai_compatible import OpenAICompatibleTransport

    base_url, handler = http_fixture
    handler.mode = "stream"
    transport = OpenAICompatibleTransport(
        base_url=base_url,
        api_key=SECRET,
        timeout=5.0,
        use_responses=True,
    )
    chunks = list(transport.stream(_prepared(stream=True)))
    text = "".join(chunk.content_delta for chunk in chunks if not chunk.done)
    assert text == "Hello"
    assert chunks[-1].done is True
    assert handler.seen[0]["path"] == "/v1/responses"
    assert json.loads(handler.seen[0]["body"])["stream"] is True


def test_non_openai_host_keeps_chat_completions(http_fixture):
    base_url, handler = http_fixture
    client = LlmClient(base_url=base_url, api_key=SECRET, timeout=5.0)
    client.complete(_prepared())
    assert handler.seen[0]["path"] == "/v1/chat/completions"
    payload = json.loads(handler.seen[0]["body"])
    assert payload["messages"][1]["content"] == "Say hello."
    assert payload["max_tokens"] == 64


def test_clients_require_usable_base_url():
    with pytest.raises(ModelClientError):
        LocalModelClient(base_url="   ")
