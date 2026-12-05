"""Focused tests for History Modal and Explicit Restore."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime, timedelta, timezone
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
from mediatrix.application.load_history import load_history
from mediatrix.application.restore_artifact_from_history import (
    restore_artifact_from_history,
)
from mediatrix.domain.conversation_turn import ConversationTurn, history_message_id
from mediatrix.domain.history_selection import HistorySelection
from mediatrix.domain.model_side import ModelSide
from mediatrix.infrastructure.artifact_store import ArtifactStore
from mediatrix.infrastructure.history_store import HistoryStore
from mediatrix.infrastructure.session_store import SessionStore
from mediatrix.infrastructure.settings_store import SettingsStore
from mediatrix.user_interface.fast_api_routes import create_app
from mediatrix.user_interface.history_modal import HistoryModal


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
        "path": tmp_path / "history.sqlite3",
    }
    configure_settings_store(None)
    configure_session_store(None)
    configure_history_store(None)
    configure_artifact_store(None)
    configure_model_caller(None)


def _turn(
    side: ModelSide,
    submission: str,
    reply: str,
    *,
    minutes: int = 0,
) -> ConversationTurn:
    return ConversationTurn(
        side=side,
        submission=submission,
        reply=reply,
        created_at=datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
        + timedelta(minutes=minutes),
    )


def test_history_order_persists_across_reload(stores: dict[str, Any]) -> None:
    history: HistoryStore = stores["history"]
    history.append(_turn(ModelSide.A, "a1-sub", "a1-reply", minutes=0))
    history.append(_turn(ModelSide.A, "a2-sub", "a2-reply", minutes=1))
    history.append(_turn(ModelSide.B, "b1-sub", "b1-reply", minutes=2))

    reloaded = HistoryStore(stores["path"])
    a_turns = reloaded.list_turns(ModelSide.A)
    b_turns = reloaded.list_turns(ModelSide.B)

    assert [t.submission for t in a_turns] == ["a1-sub", "a2-sub"]
    assert [t.reply for t in a_turns] == ["a1-reply", "a2-reply"]
    assert [t.submission for t in b_turns] == ["b1-sub"]
    assert all(isinstance(t.id, int) and t.id >= 1 for t in a_turns + b_turns)
    first_id = a_turns[0].id
    second_id = a_turns[1].id
    assert first_id is not None and second_id is not None
    assert first_id < second_id


def test_side_isolation_for_load_and_store(stores: dict[str, Any]) -> None:
    history: HistoryStore = stores["history"]
    history.append(_turn(ModelSide.A, "only-a", "reply-a"))
    history.append(_turn(ModelSide.B, "only-b", "reply-b"))

    a_loaded = load_history(ModelSide.A, store=history)
    b_loaded = load_history(ModelSide.B, store=history)

    assert len(a_loaded) == 1
    assert a_loaded[0].submission == "only-a"
    assert len(b_loaded) == 1
    assert b_loaded[0].submission == "only-b"
    assert history.count(ModelSide.A) == 1
    assert history.count(ModelSide.B) == 1
    assert history.count() == 2


def test_restore_exact_text_and_order_for_single_and_range(
    stores: dict[str, Any],
) -> None:
    history: HistoryStore = stores["history"]
    artifacts: ArtifactStore = stores["artifacts"]
    first = history.append(_turn(ModelSide.A, "sub-one", "reply-one", minutes=0))
    second = history.append(_turn(ModelSide.A, "sub-two", "reply-two", minutes=1))
    assert first.id is not None and second.id is not None
    artifacts.put(ModelSide.A, "prior panel text")
    artifacts.put(ModelSide.B, "b untouched")

    single = restore_artifact_from_history(
        ModelSide.A,
        HistorySelection(
            side=ModelSide.A,
            start_id=history_message_id(first.id, "reply"),
            end_id=history_message_id(first.id, "reply"),
        ),
        history_store=history,
        artifact_store=artifacts,
    )
    assert single.text == "reply-one"
    assert artifacts.get(ModelSide.A) == "reply-one"

    ranged = restore_artifact_from_history(
        ModelSide.A,
        {
            "side": "a",
            "start_id": history_message_id(first.id, "submission"),
            "end_id": history_message_id(second.id, "reply"),
        },
        history_store=history,
        artifact_store=artifacts,
    )
    assert ranged.text == "sub-one\n\nreply-one\n\nsub-two\n\nreply-two"
    assert artifacts.get(ModelSide.A) == ranged.text
    assert artifacts.get(ModelSide.B) == "b untouched"


def test_rejects_invalid_and_cross_side_selections(stores: dict[str, Any]) -> None:
    history: HistoryStore = stores["history"]
    artifacts: ArtifactStore = stores["artifacts"]
    a_turn = history.append(_turn(ModelSide.A, "a-sub", "a-reply"))
    b_turn = history.append(_turn(ModelSide.B, "b-sub", "b-reply"))
    assert a_turn.id is not None and b_turn.id is not None
    artifacts.put(ModelSide.A, "keep-a")
    artifacts.put(ModelSide.B, "keep-b")

    with pytest.raises(ValueError, match="does not match"):
        restore_artifact_from_history(
            ModelSide.A,
            HistorySelection(
                side=ModelSide.B,
                start_id=history_message_id(b_turn.id, "reply"),
                end_id=history_message_id(b_turn.id, "reply"),
            ),
            history_store=history,
            artifact_store=artifacts,
        )

    with pytest.raises(ValueError, match="unknown history message id"):
        restore_artifact_from_history(
            ModelSide.A,
            HistorySelection(
                side=ModelSide.A,
                start_id=history_message_id(b_turn.id, "reply"),
                end_id=history_message_id(b_turn.id, "reply"),
            ),
            history_store=history,
            artifact_store=artifacts,
        )

    with pytest.raises(ValueError, match="unknown history message id"):
        restore_artifact_from_history(
            ModelSide.A,
            HistorySelection(
                side=ModelSide.A,
                start_id="999:reply",
                end_id="999:reply",
            ),
            history_store=history,
            artifact_store=artifacts,
        )

    with pytest.raises(ValueError, match="precedes start"):
        HistorySelection(
            side=ModelSide.A,
            start_id=history_message_id(a_turn.id, "reply"),
            end_id=history_message_id(a_turn.id, "submission"),
        ).extract_text(history.list_turns(ModelSide.A))

    with pytest.raises(ValueError, match="invalid history message id"):
        HistorySelection(side=ModelSide.A, start_id="bad", end_id="bad")

    assert artifacts.get(ModelSide.A) == "keep-a"
    assert artifacts.get(ModelSide.B) == "keep-b"
    assert history.count(ModelSide.A) == 1
    assert history.count(ModelSide.B) == 1


def test_message_ids_rejects_invalid_interior_and_skipped(
    stores: dict[str, Any],
) -> None:
    """message_ids must exactly match an ordered contiguous same-side sequence."""
    history: HistoryStore = stores["history"]
    artifacts: ArtifactStore = stores["artifacts"]
    first = history.append(_turn(ModelSide.A, "a1-sub", "a1-reply", minutes=0))
    second = history.append(_turn(ModelSide.A, "a2-sub", "a2-reply", minutes=1))
    other = history.append(_turn(ModelSide.B, "b-sub", "b-reply", minutes=2))
    assert first.id is not None and second.id is not None and other.id is not None
    artifacts.put(ModelSide.A, "keep-a-panel")
    artifacts.put(ModelSide.B, "keep-b-panel")

    a1_sub = history_message_id(first.id, "submission")
    a1_reply = history_message_id(first.id, "reply")
    a2_sub = history_message_id(second.id, "submission")
    a2_reply = history_message_id(second.id, "reply")
    b_reply = history_message_id(other.id, "reply")

    with pytest.raises(ValueError, match="unknown history message id"):
        restore_artifact_from_history(
            ModelSide.A,
            {
                "side": "a",
                "message_ids": [a1_sub, "999:reply", a1_reply],
            },
            history_store=history,
            artifact_store=artifacts,
        )
    assert artifacts.get(ModelSide.A) == "keep-a-panel"

    with pytest.raises(ValueError, match="unknown history message id"):
        restore_artifact_from_history(
            ModelSide.A,
            {
                "side": "a",
                "message_ids": [a1_sub, b_reply, a1_reply],
            },
            history_store=history,
            artifact_store=artifacts,
        )
    assert artifacts.get(ModelSide.A) == "keep-a-panel"

    with pytest.raises(ValueError, match="ordered contiguous sequence"):
        restore_artifact_from_history(
            ModelSide.A,
            {
                "side": "a",
                "message_ids": [a1_sub, a2_sub],
            },
            history_store=history,
            artifact_store=artifacts,
        )
    assert artifacts.get(ModelSide.A) == "keep-a-panel"

    # Skipping a1_reply between endpoints must not silently restore it.
    with pytest.raises(ValueError, match="ordered contiguous sequence"):
        restore_artifact_from_history(
            ModelSide.A,
            {
                "side": "a",
                "message_ids": [a1_sub, a2_reply],
            },
            history_store=history,
            artifact_store=artifacts,
        )
    assert artifacts.get(ModelSide.A) == "keep-a-panel"
    assert artifacts.get(ModelSide.B) == "keep-b-panel"
    assert history.count(ModelSide.A) == 2
    assert history.count(ModelSide.B) == 1

    ok = restore_artifact_from_history(
        ModelSide.A,
        {"side": "a", "message_ids": [a1_sub, a1_reply, a2_sub]},
        history_store=history,
        artifact_store=artifacts,
    )
    assert ok.text == "a1-sub\n\na1-reply\n\na2-sub"
    assert artifacts.get(ModelSide.A) == ok.text


def test_restore_does_not_mutate_history_or_call_model(
    stores: dict[str, Any],
) -> None:
    history: HistoryStore = stores["history"]
    artifacts: ArtifactStore = stores["artifacts"]
    calls: list[object] = []

    async def forbidden_caller(prepared: object) -> str:
        calls.append(prepared)
        return "should not run"

    configure_model_caller(forbidden_caller)
    turn = history.append(_turn(ModelSide.B, "ask", "answer"))
    assert turn.id is not None
    before = [t.to_mapping() for t in history.list_turns(ModelSide.B)]

    restored = restore_artifact_from_history(
        ModelSide.B,
        {
            "side": "b",
            "message_id": history_message_id(turn.id, "submission"),
        },
        history_store=history,
        artifact_store=artifacts,
    )

    assert restored.text == "ask"
    assert calls == []
    after = [t.to_mapping() for t in history.list_turns(ModelSide.B)]
    assert after == before
    assert history.count() == 1


def test_modal_open_and_selection_leave_panel_untouched(
    stores: dict[str, Any],
) -> None:
    history: HistoryStore = stores["history"]
    artifacts: ArtifactStore = stores["artifacts"]
    turn = history.append(_turn(ModelSide.A, "sub", "reply-text"))
    assert turn.id is not None
    artifacts.put(ModelSide.A, "original panel")

    modal = HistoryModal(
        ModelSide.A,
        history_store=history,
        artifact_store=artifacts,
    )
    loaded = modal.open()
    assert len(loaded) == 1
    assert artifacts.get(ModelSide.A) == "original panel"

    selection = modal.set_selection(history_message_id(turn.id, "reply"))
    assert selection.start_id.endswith(":reply")
    assert artifacts.get(ModelSide.A) == "original panel"
    assert history.count(ModelSide.A) == 1

    restored = modal.confirm_restore()
    assert restored.text == "reply-text"
    assert artifacts.get(ModelSide.A) == "reply-text"


def test_history_modal_render_uses_stable_message_ids(
    stores: dict[str, Any],
) -> None:
    history: HistoryStore = stores["history"]
    turn = history.append(_turn(ModelSide.B, "left", "right"))
    assert turn.id is not None
    html = HistoryModal(ModelSide.B).render(history.list_turns(ModelSide.B))
    assert f'data-history-message-id="{turn.id}:submission"' in html
    assert f'data-history-message-id="{turn.id}:reply"' in html
    assert "data-history-restore=\"b\"" in html
    assert "modal-dialog-scrollable" in html


def test_history_api_load_and_restore(stores: dict[str, Any]) -> None:
    history: HistoryStore = stores["history"]
    artifacts: ArtifactStore = stores["artifacts"]
    first = history.append(_turn(ModelSide.A, "s1", "r1"))
    second = history.append(_turn(ModelSide.A, "s2", "r2"))
    assert first.id is not None and second.id is not None
    artifacts.put(ModelSide.A, "before")

    client = TestClient(create_app())
    listed = client.get("/api/history/a")
    assert listed.status_code == 200
    payload = listed.json()
    assert payload["side"] == "a"
    assert len(payload["turns"]) == 2
    assert payload["turns"][0]["id"] == first.id
    assert payload["turns"][0]["messages"][0]["id"] == f"{first.id}:submission"
    assert payload["turns"][1]["reply"] == "r2"

    bad = client.post(
        "/api/history/a/restore",
        json={
            "side": "b",
            "message_id": history_message_id(second.id, "reply"),
        },
    )
    assert bad.status_code == 400
    assert artifacts.get(ModelSide.A) == "before"

    ok = client.post(
        "/api/history/a/restore",
        json={
            "start_id": history_message_id(first.id, "reply"),
            "end_id": history_message_id(second.id, "submission"),
        },
    )
    assert ok.status_code == 200
    assert ok.json()["text"] == "r1\n\ns2"
    assert artifacts.get(ModelSide.A) == "r1\n\ns2"
    assert history.count(ModelSide.A) == 2
