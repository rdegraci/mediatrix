import json

import pytest
from fastapi.testclient import TestClient

from mediatrix.application import _settings_support
from mediatrix.application._send_execution import stream_events_from_text_chunks
from mediatrix.domain.generation_status import reset_generation_statuses
from mediatrix.user_interface.fast_api_routes import create_app


@pytest.fixture(autouse=True)
def isolate_settings_and_status(monkeypatch):
    # Restore the shared SettingsPage binding after each app factory test.
    configure = _settings_support.configure_settings_store
    names = tuple(configure.__code__.co_names)
    for name in names:
        if name in vars(_settings_support):
            monkeypatch.setattr(_settings_support, name, getattr(_settings_support, name))
    reset_generation_statuses()
    yield
    reset_generation_statuses()


def test_pages_assets_and_invalid_sides(tmp_path):
    with TestClient(create_app(data_root=tmp_path)) as client:
        workspace = client.get("/")
        assert workspace.status_code == 200
        assert all(marker in workspace.text for marker in (
            'id="artifact-a"', 'id="artifact-b"', 'id="gear-menu"', 'data-row="stream-inspection"',
        ))
        for path in ("/settings", "/static/app.js", "/static/app.css",
                     "/vendor/bootstrap/css/bootstrap.min.css", "/vendor/bootstrap/js/bootstrap.min.js"):
            assert client.get(path).status_code == 200, path
        assert client.get("/api/history/c").status_code == 404
        assert client.put("/api/artifacts/c", json={"text": "test"}).status_code == 404
        assert client.post("/api/history/c/restore", json={}).status_code == 404
        assert client.post("/api/send/c/stream", json={}).status_code == 404
        assert client.post("/api/settings/reset/c").status_code == 404


def test_sends_restore_and_failed_generation(tmp_path):
    requests = []

    async def model(request):
        requests.append(request)
        if len(requests) == 3:
            raise RuntimeError("controlled failure")
        return stream_events_from_text_chunks(["final-", str(len(requests))])

    with TestClient(create_app(data_root=tmp_path, stream_caller=model)) as client:
        defaults = client.get("/api/settings").json()
        for side in ("a", "b"):
            seeded = {
                **defaults[side],
                "model": f"merge-model-{side}",
            }
            assert client.put("/api/settings", json={side: seeded}).status_code == 200
            assert client.put(
                f"/api/artifacts/{side}",
                json={"text": side, "revision": 2},
            ).status_code == 200
        assert not requests
        submission = {"source_text": "edited A", "instruction": "review", "compose_mode": "prepend"}
        sent = client.post("/api/send/b", json=submission)
        assert sent.status_code == 200, sent.text
        assert sent.json()["text"] == "final-1"
        assert requests[0].stream
        assert requests[0].messages[-1]["content"] == "review\n\nedited A"
        streamed = client.post("/api/send/a/stream", json={"source_text": "edited B"})
        assert streamed.status_code == 200
        frames = [json.loads(line[6:]) for line in streamed.text.splitlines() if line.startswith("data: ")]
        assert frames[-1]["event"] == "final"
        assert frames[-1]["text"] == "final-2"
        turn = client.get("/api/history/b").json()["turns"][0]
        assert client.get("/api/artifacts/b").json()["text"] == "final-1"
        begin, end = turn["messages"]
        restored = client.post("/api/history/b/restore", json={"start_id": begin["id"], "end_id": end["id"]})
        assert restored.status_code == 200, restored.text
        prior = restored.json()["text"]
        assert prior == "review\n\nedited A\n\nfinal-1"
        assert len(requests) == 2
        assert client.post("/api/send/b", json={"source_text": "retry"}).status_code == 502
        assert client.get("/api/artifacts/b").json()["text"] == prior
        assert len(client.get("/api/history/b").json()["turns"]) == 1
        assert not client.get("/api/generation/b").json()["is_generating"]


def test_settings_persist_and_reset_after_restart(tmp_path):
    with TestClient(create_app(data_root=tmp_path)) as client:
        defaults = client.get("/api/settings").json()
        settings = {**defaults["a"], "role_label": "Local reviewer"}
        saved = client.put("/api/settings", json={"a": settings})
        assert saved.status_code == 200, saved.text
    with TestClient(create_app(data_root=tmp_path)) as client:
        assert client.get("/api/settings").json()["a"]["role_label"] == "Local reviewer"
        reset = client.post("/api/settings/reset/a")
        assert reset.status_code == 200
        assert reset.json()["a"] == defaults["a"]
