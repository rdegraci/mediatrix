"""Focused tests for Editable Working Artifacts."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from mediatrix.application._send_support import (
    configure_artifact_store,
    configure_history_store,
    configure_model_caller,
    configure_session_store,
)
from mediatrix.application._settings_support import configure_settings_store
from mediatrix.application.save_working_artifact import (
    load_working_artifact,
    save_working_artifact,
)
from mediatrix.domain.model_side import ModelSide
from mediatrix.domain.working_artifact import WorkingArtifact
from mediatrix.infrastructure.artifact_store import ArtifactStore
from mediatrix.infrastructure.history_store import HistoryStore
from mediatrix.infrastructure.session_store import SessionStore
from mediatrix.infrastructure.settings_store import SettingsStore
from mediatrix.user_interface.artifact_panel_a import ArtifactPanelA
from mediatrix.user_interface.artifact_panel_b import ArtifactPanelB
from mediatrix.user_interface.fast_api_routes import create_app
from mediatrix.user_interface.send_to_a_button import SendToAButton
from mediatrix.user_interface.send_to_b_button import SendToBButton


@pytest.fixture
def artifact_store(tmp_path: Path) -> Iterator[ArtifactStore]:
    store = ArtifactStore(tmp_path / "artifacts.sqlite3")
    configure_artifact_store(store)
    yield store
    configure_artifact_store(None)


@pytest.fixture
def stores(tmp_path: Path) -> Iterator[dict[str, Any]]:
    settings = SettingsStore(tmp_path / "settings.sqlite3")
    session = SessionStore(tmp_path / "session.sqlite3")
    history = HistoryStore(tmp_path / "history.sqlite3")
    artifacts = ArtifactStore(tmp_path / "artifacts.sqlite3")
    configure_settings_store(settings)
    configure_session_store(session)
    configure_history_store(history)
    configure_artifact_store(artifacts)
    configure_model_caller(None)
    yield {
        "settings": settings,
        "session": session,
        "history": history,
        "artifacts": artifacts,
    }
    configure_settings_store(None)
    configure_session_store(None)
    configure_history_store(None)
    configure_artifact_store(None)
    configure_model_caller(None)


def test_model_side_opposite() -> None:
    assert ModelSide.A.opposite is ModelSide.B
    assert ModelSide.B.opposite is ModelSide.A


def test_side_isolation(artifact_store: ArtifactStore) -> None:
    save_working_artifact(ModelSide.A, "only A", store=artifact_store)
    save_working_artifact(ModelSide.B, "only B", store=artifact_store)

    assert load_working_artifact(ModelSide.A, store=artifact_store).text == "only A"
    assert load_working_artifact(ModelSide.B, store=artifact_store).text == "only B"

    save_working_artifact(ModelSide.A, "A changed", store=artifact_store)
    assert load_working_artifact(ModelSide.A, store=artifact_store).text == "A changed"
    assert load_working_artifact(ModelSide.B, store=artifact_store).text == "only B"


def test_exact_text_round_trip_blank_and_multiline(artifact_store: ArtifactStore) -> None:
    cases = [
        "",
        "\n",
        "line one\n\nline three\n",
        "  leading and trailing spaces  ",
        "tabs\tand\r\ncrlf",
    ]
    for index, text in enumerate(cases):
        side = ModelSide.A if index % 2 == 0 else ModelSide.B
        saved = save_working_artifact(
            side,
            text,
            revision=index + 1,
            store=artifact_store,
        )
        assert saved.text == text
        loaded = load_working_artifact(side, store=artifact_store)
        assert loaded.text == text
        assert loaded.revision == index + 1


def test_reload_persistence_across_store_reopen(tmp_path: Path) -> None:
    db_path = tmp_path / "artifacts.sqlite3"
    first = ArtifactStore(db_path)
    save_working_artifact(
        ModelSide.A,
        "persist A\nsecond line",
        revision=4,
        store=first,
    )
    save_working_artifact(ModelSide.B, "", revision=1, store=first)
    first.close()

    reopened = ArtifactStore(db_path)
    assert load_working_artifact(ModelSide.A, store=reopened).text == (
        "persist A\nsecond line"
    )
    assert load_working_artifact(ModelSide.A, store=reopened).revision == 4
    assert load_working_artifact(ModelSide.B, store=reopened).text == ""
    assert load_working_artifact(ModelSide.B, store=reopened).revision == 1


def test_older_revision_cannot_overwrite_newer_on_reload(
    artifact_store: ArtifactStore,
) -> None:
    """Out-of-order saves must keep the newer persisted revision after reload."""
    newer = save_working_artifact(
        ModelSide.A,
        "revision two text",
        revision=2,
        store=artifact_store,
    )
    assert newer.text == "revision two text"
    assert newer.revision == 2

    stale = save_working_artifact(
        ModelSide.A,
        "revision one text",
        revision=1,
        store=artifact_store,
    )
    assert stale.text == "revision two text"
    assert stale.revision == 2

    reloaded = load_working_artifact(ModelSide.A, store=artifact_store)
    assert reloaded.text == "revision two text"
    assert reloaded.revision == 2


def test_editing_alone_does_not_send(stores: dict[str, Any]) -> None:
    calls: list[object] = []

    async def caller(prepared: object) -> str:
        calls.append(prepared)
        return "should not run"

    configure_model_caller(caller)  # type: ignore[arg-type]
    save_working_artifact(
        ModelSide.A,
        WorkingArtifact(side=ModelSide.A, text="draft only", revision=2),
        store=stores["artifacts"],
    )
    save_working_artifact(
        ModelSide.B,
        "other draft",
        revision=3,
        store=stores["artifacts"],
    )

    assert calls == []
    assert stores["history"].list_turns(ModelSide.A) == []
    assert stores["history"].list_turns(ModelSide.B) == []
    assert stores["session"].get_last_sent(ModelSide.A) is None
    assert stores["session"].get_last_sent(ModelSide.B) is None


def test_panels_expose_current_text_for_opposite_send() -> None:
    panel_a = ArtifactPanelA(text="left seed")
    panel_b = ArtifactPanelB(text="right seed")

    panel_a.edit("left live edit")
    panel_b.edit("right live edit")

    source_for_b = panel_a.source_for_opposite_send()
    source_for_a = panel_b.source_for_opposite_send()

    assert source_for_b.side is ModelSide.A
    assert source_for_b.text == "left live edit"
    assert source_for_a.side is ModelSide.B
    assert source_for_a.text == "right live edit"

    send_b = SendToBButton().build_request(source_text=panel_a.current_text)
    send_a = SendToAButton().build_request(source_text=panel_b.current_text)
    assert send_b["source_text"] == "left live edit"
    assert send_a["source_text"] == "right live edit"
    assert send_b["direction"] == "to_b"
    assert send_a["direction"] == "to_a"


def test_delayed_save_response_does_not_replace_newer_edits() -> None:
    panel = ArtifactPanelA(text="v0", revision=0)
    panel.edit("v1")
    assert panel.revision == 1
    assert panel.current_text == "v1"

    # Simulate an in-flight save for revision 1 while the user keeps typing.
    panel.edit("v2")
    assert panel.revision == 2

    accepted = panel.apply_save_response("v1", revision=1)
    assert accepted is False
    assert panel.current_text == "v2"
    assert panel.revision == 2

    accepted_latest = panel.apply_save_response("v2", revision=2)
    assert accepted_latest is True
    assert panel.current_text == "v2"

    panel_b = ArtifactPanelB()
    panel_b.edit("first")
    panel_b.edit("second")
    assert panel_b.apply_save_response("first", revision=1) is False
    assert panel_b.current_text == "second"


def test_working_artifact_apply_save_response_domain() -> None:
    artifact = WorkingArtifact(side=ModelSide.B, text="old", revision=3)
    stale = artifact.apply_save_response("stale", response_revision=2)
    assert stale is artifact
    assert stale.text == "old"

    fresh = artifact.apply_save_response("new", response_revision=3)
    assert fresh.text == "new"
    assert fresh.revision == 3


def test_api_put_get_round_trip_and_isolation(stores: dict[str, Any]) -> None:
    client = TestClient(create_app())

    put_a = client.put(
        "/api/artifacts/a",
        json={"text": "alpha\nbeta", "revision": 5},
    )
    assert put_a.status_code == 200
    assert put_a.json() == {
        "side": "a",
        "text": "alpha\nbeta",
        "revision": 5,
    }

    put_b = client.put("/api/artifacts/b", json={"text": "", "revision": 1})
    assert put_b.status_code == 200
    assert put_b.json()["text"] == ""

    get_a = client.get("/api/artifacts/a")
    assert get_a.status_code == 200
    assert get_a.json()["text"] == "alpha\nbeta"
    assert get_a.json()["revision"] == 5

    get_b = client.get("/api/artifacts/b")
    assert get_b.json()["text"] == ""
    assert get_b.json()["revision"] == 1

    # Editing via PUT does not create history or last-sent.
    assert stores["history"].list_turns(ModelSide.A) == []
    assert stores["history"].list_turns(ModelSide.B) == []
    assert stores["session"].get_last_sent(ModelSide.A) is None

    workspace = client.get("/")
    assert workspace.status_code == 200
    assert "alpha\nbeta" in workspace.text
    assert 'data-revision="5"' in workspace.text
    # Persistence lives in app.js (workspace_artifacts.js is not wired).
    assert "/static/app.js" in workspace.text

    js = client.get("/static/app.js")
    assert js.status_code == 200
    assert b"queueSave" in js.content
    assert b"/api/artifacts/" in js.content
    assert b"savedRevision" in js.content


def test_api_rejects_non_string_text(stores: dict[str, Any]) -> None:
    client = TestClient(create_app())
    response = client.put("/api/artifacts/a", json={"text": 123})
    assert response.status_code == 400
