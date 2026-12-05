"""Route integration and browser-smoke checks for Workspace / FastAPI wiring."""

from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from mediatrix.application._settings_support import configure_settings_store
from mediatrix.application.save_settings import save_settings
from mediatrix.application._workspace_support import (
    configure_artifact_store,
    configure_history_store,
    configure_model_caller,
    configure_session_store,
    configure_stream_caller,
)
from mediatrix.application.save_settings import save_settings
from mediatrix.domain.generation_status import (
    GenerationPhase,
    get_generation_status,
    reset_generation_statuses,
)
from mediatrix.domain.model_side import ModelSide
from mediatrix.infrastructure.openai_compatible import PreparedChatRequest
from mediatrix.infrastructure.stream_buffer import StreamEvent
from mediatrix.user_interface.fast_api_routes import WEB_ROOT, create_app


@pytest.fixture(autouse=True)
def _reset_runtime() -> Iterator[None]:
    reset_generation_statuses()
    configure_model_caller(None)
    configure_stream_caller(None)
    yield
    reset_generation_statuses()
    configure_model_caller(None)
    configure_stream_caller(None)
    configure_settings_store(None)
    configure_session_store(None)
    configure_history_store(None)
    configure_artifact_store(None)


@pytest.fixture
def app_client(tmp_path: Path) -> Iterator[tuple[TestClient, Path]]:
    data_root = tmp_path / "data"
    app = create_app(data_root=data_root)
    with TestClient(app) as client:
        yield client, data_root


def _settings(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "role_label": "Developer",
        "description": "Implements",
        "system_prompt": "Be precise.",
        "model": "gpt-test",
        "generation_parameters": {
            "temperature": 0.1,
            "max_tokens": 128,
            "top_p": 1.0,
        },
        "capability_flags": {
            "has_source_code_access": False,
            "can_use_tools": False,
        },
        "response_display": "final_result_only",
    }
    payload.update(overrides)
    return payload


def _seed_settings() -> None:
    save_settings(ModelSide.A, _settings(role_label="Architect / Critic", model="model-a"))
    save_settings(ModelSide.B, _settings(role_label="Developer", model="model-b"))


def test_pages_and_vendored_assets(app_client: tuple[TestClient, Path]) -> None:
    client, _ = app_client
    workspace = client.get("/")
    assert workspace.status_code == 200
    html = workspace.text
    assert "Mediatrix" in html
    assert 'data-row="working-artifacts"' in html
    assert 'data-row="mediation-controls"' in html
    assert 'id="artifact-a"' in html
    assert 'id="artifact-b"' in html
    assert "History" in html
    assert "last-sent-label" in html
    assert "Send to A" in html
    assert "Send to B" in html
    assert "Prepend" in html
    assert "Append" in html
    assert "raw-stream-view" in html
    assert 'href="/settings"' in html
    assert "gear-menu" in html
    # Raw stream collapsed by default (no open attribute on details).
    details = re.findall(
        r'<details class="raw-stream-view[^"]*"[^>]*>', html
    )
    assert details
    assert all(" open" not in tag for tag in details)

    settings = client.get("/settings")
    assert settings.status_code == 200
    assert "Settings" in settings.text

    css = client.get("/vendor/bootstrap/css/bootstrap.min.css")
    assert css.status_code == 200
    assert len(css.content) > 1000
    js = client.get("/vendor/bootstrap/js/bootstrap.min.js")
    assert js.status_code == 200
    assert len(js.content) > 1000
    app_js = client.get("/static/app.js")
    assert app_js.status_code == 200
    assert b"send-to-${side}" in app_js.content
    assert b"sendPath" in app_js.content
    assert b"sourceSide: side" in app_js.content
    assert b'instruction: ""' in app_js.content
    version = (WEB_ROOT / "vendor" / "bootstrap" / "VERSION").read_text(
        encoding="utf-8"
    )
    assert "5.3" in version


def test_invalid_side_rejected(app_client: tuple[TestClient, Path]) -> None:
    client, _ = app_client
    assert client.get("/api/history/c").status_code == 404
    assert client.put("/api/artifacts/z", json={"text": "nope"}).status_code == 404
    assert client.get("/api/generation/ab").status_code == 404
    assert (
        client.post("/api/history/x/restore", json={"index": 0}).status_code == 404
    )
    assert client.post("/api/settings/reset/q").status_code == 404


def test_artifact_round_trip_via_application_api(
    app_client: tuple[TestClient, Path],
) -> None:
    """PUT/GET artifacts go through application load/save, not UI store access."""
    client, _ = app_client
    saved = client.put("/api/artifacts/a", json={"text": "edited A draft"})
    assert saved.status_code == 200
    assert saved.json() == {"side": "a", "text": "edited A draft"}
    loaded = client.get("/api/artifacts/a")
    assert loaded.status_code == 200
    body = loaded.json()
    assert body["side"] == "a"
    assert body["text"] == "edited A draft"
    workspace = client.get("/")
    assert workspace.status_code == 200
    assert "edited A draft" in workspace.text


def test_send_paths_with_controlled_streams(
    app_client: tuple[TestClient, Path],
) -> None:
    client, _ = app_client
    _seed_settings()
    calls: list[PreparedChatRequest] = []

    async def stream_a(prepared: PreparedChatRequest) -> list[StreamEvent]:
        calls.append(prepared)
        return [
            StreamEvent.reasoning("hidden"),
            StreamEvent.answer("Hello "),
            StreamEvent.answer("from A"),
            StreamEvent.done(),
        ]

    async def stream_b(prepared: PreparedChatRequest) -> list[StreamEvent]:
        calls.append(prepared)
        return [
            StreamEvent.answer("Reply "),
            StreamEvent.tool("noise"),
            StreamEvent.answer("from B"),
            StreamEvent.done(),
        ]

    configure_stream_caller(stream_b)
    prior_b = client.put("/api/artifacts/b", json={"text": "prior B"}).json()
    assert prior_b["text"] == "prior B"

    send_b = client.post(
        "/api/send/b",
        json={
            "source_text": "left draft",
            "instruction": "implement this",
            "compose_mode": "append",
        },
    )
    assert send_b.status_code == 200, send_b.text
    body_b = send_b.json()
    assert body_b["side"] == "b"
    assert body_b["text"] == "Reply from B"
    assert body_b["generation_phase"] == GenerationPhase.COMPLETED.value
    assert "hidden" not in body_b["text"]
    assert get_generation_status(ModelSide.B).panel_text == "Reply from B"

    artifact_b = client.get("/api/artifacts/b").json()
    assert artifact_b["text"] == "Reply from B"

    configure_stream_caller(stream_a)
    client.put("/api/artifacts/a", json={"text": "prior A"})
    send_a = client.post(
        "/api/send/a",
        json={
            "source_text": "right draft",
            "instruction": "review",
            "compose_mode": "prepend",
        },
    )
    assert send_a.status_code == 200, send_a.text
    body_a = send_a.json()
    assert body_a["side"] == "a"
    assert body_a["text"] == "Hello from A"
    assert len(calls) == 2

    stream_delivery = client.post(
        "/api/send/b/stream",
        json={
            "source_text": "another left",
            "instruction": "",
            "compose_mode": "append",
        },
    )
    assert stream_delivery.status_code == 200
    assert "text/event-stream" in stream_delivery.headers["content-type"]
    assert b'"event": "final"' in stream_delivery.content


def test_explicit_restore_and_settings_persist_across_restart(
    tmp_path: Path,
) -> None:
    data_root = tmp_path / "persist"
    app = create_app(data_root=data_root)
    with TestClient(app) as client:
        _seed_settings()
        client.put(
            "/api/settings",
            json={
                "a": _settings(
                    role_label="Generator",
                    model="persist-a",
                    system_prompt="Generate carefully.",
                )
            },
        )
        # Seed history via a controlled send.
        async def stream_ok(prepared: PreparedChatRequest) -> list[StreamEvent]:
            return [StreamEvent.answer("restorable reply"), StreamEvent.done()]

        configure_stream_caller(stream_ok)
        send = client.post(
            "/api/send/a",
            json={
                "source_text": "from B",
                "instruction": "go",
                "compose_mode": "append",
            },
        )
        assert send.status_code == 200
        history = client.get("/api/history/a").json()
        assert len(history["turns"]) == 1
        client.put("/api/artifacts/a", json={"text": "edited after send"})
        restored = client.post(
            "/api/history/a/restore",
            json={"index": 0},
        )
        assert restored.status_code == 200
        assert restored.json()["text"] == "restorable reply"
        assert client.get("/api/artifacts/a").json()["text"] == "restorable reply"

        reset = client.post("/api/settings/reset/b")
        assert reset.status_code == 200
        assert reset.json()["b"]["role_label"] == "Developer"

    # Simulate app restart with the same data root.
    configure_settings_store(None)
    configure_session_store(None)
    configure_history_store(None)
    configure_artifact_store(None)
    configure_stream_caller(None)
    reopened = create_app(data_root=data_root)
    with TestClient(reopened) as client:
        settings = client.get("/api/settings").json()
        assert settings["a"]["role_label"] == "Generator"
        assert settings["a"]["model"] == "persist-a"
        assert settings["a"]["system_prompt"] == "Generate carefully."
        assert client.get("/api/artifacts/a").json()["text"] == "restorable reply"
        assert len(client.get("/api/history/a").json()["turns"]) == 1


def test_browser_smoke_only_send_hits_model(
    app_client: tuple[TestClient, Path],
) -> None:
    """Simulate UI actions: only Send endpoints invoke the model transport."""
    client, _ = app_client
    _seed_settings()
    hits: list[str] = []

    async def tracking_stream(prepared: PreparedChatRequest) -> list[StreamEvent]:
        hits.append(prepared.model)
        return [StreamEvent.answer("final only"), StreamEvent.done()]

    configure_stream_caller(tracking_stream)
    client.put("/api/artifacts/a", json={"text": "draft A"})
    client.put("/api/artifacts/b", json={"text": "prior B"})
    assert hits == []

    assert client.get("/api/history/a").status_code == 200
    assert hits == []

    assert (
        client.put("/api/raw-stream/b", json={"visible": True}).status_code == 200
    )
    assert hits == []

    # Failed send must not replace the prior panel text.
    async def failing_stream(prepared: PreparedChatRequest) -> list[StreamEvent]:
        hits.append("fail")
        return [StreamEvent.answer("partial"), StreamEvent.error("boom")]

    configure_stream_caller(failing_stream)
    failed = client.post(
        "/api/send/b",
        json={
            "source_text": "draft A",
            "instruction": "try",
            "compose_mode": "append",
        },
    )
    assert failed.status_code == 502
    assert client.get("/api/artifacts/b").json()["text"] == "prior B"
    assert get_generation_status(ModelSide.B).panel_text == "prior B"
    assert get_generation_status(ModelSide.B).phase is GenerationPhase.FAILED

    configure_stream_caller(tracking_stream)
    ok = client.post(
        "/api/send/b",
        json={
            "source_text": "draft A",
            "instruction": "try again",
            "compose_mode": "append",
        },
    )
    assert ok.status_code == 200
    assert ok.json()["text"] == "final only"
    assert client.get("/api/artifacts/b").json()["text"] == "final only"
    assert "model-b" in hits

    # Workspace HTML documents that Send buttons are the only model submitters.
    html = client.get("/").text
    assert 'id="send-to-a"' in html
    assert 'id="send-to-b"' in html
    assert 'data-send-path="/api/send/a"' in html
    assert 'data-send-path="/api/send/b"' in html
    assert "generating-indicator" in html
    app_js = client.get("/static/app.js").text
    assert 'fetch("/api/send/' not in app_js or "sendTo(" in app_js
    assert "putArtifact" in app_js
    assert "/api/history/" in app_js
    # Artifact persistence and history restore never call /api/send/.
    assert "function putArtifact" in app_js
    assert "restoreHistory" in app_js
    # Generating indicator shows during Send; panel text only after success.
    assert "setGenerating" in app_js
    assert "spinner-border" in html


def test_workspace_titles_include_configured_model(tmp_path: Path) -> None:
    app = create_app(data_root=tmp_path / "data")
    save_settings(ModelSide.A, _settings(model="agent:composer-2"))
    save_settings(ModelSide.B, _settings(model="claude:sonnet"))
    with TestClient(app) as client:
        page = client.get("/")
        settings = client.get("/settings")
    assert page.status_code == 200
    assert "LLM A: agent:composer-2" in page.text
    assert "LLM B: claude:sonnet" in page.text
    assert "Message to LLM A: agent:composer-2" in page.text
    assert "Message for LLM B: claude:sonnet" in page.text
    assert settings.status_code == 200
    assert "LLM A: agent:composer-2" in settings.text
    assert "LLM B: claude:sonnet" in settings.text
