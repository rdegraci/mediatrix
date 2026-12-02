"""Reset session clears history and vendor continuity."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from mediatrix.application.reset_session import reset_session
from mediatrix.domain.conversation_turn import ConversationTurn
from mediatrix.domain.generation_status import GenerationPhase, get_generation_status
from mediatrix.domain.model_side import ModelSide
from mediatrix.infrastructure.history_store import HistoryStore
from mediatrix.infrastructure.session_store import SessionStore
from mediatrix.server import create_app


def test_reset_session_clears_history_and_vendor_id(tmp_path: Path) -> None:
    history = HistoryStore(tmp_path / "history.sqlite3")
    session = SessionStore(tmp_path / "session.sqlite3")
    history.append(
        ConversationTurn(
            ModelSide.B,
            "hello",
            "world",
            datetime.now(timezone.utc),
        )
    )
    session.set_vendor_session_id(ModelSide.B, "chat-old")
    status = get_generation_status(ModelSide.B)
    status.complete("old reply")
    status.raw_events = ({"kind": "tool", "text": "x"},)

    result = reset_session(
        ModelSide.B, history_store=history, session_store=session
    )
    assert result["cleared_turns"] == 1
    assert history.count(ModelSide.B) == 0
    assert session.get_vendor_session_id(ModelSide.B) is None
    assert status.phase is GenerationPhase.IDLE
    assert status.raw_events == ()
    assert status.final_reply is None


def test_settings_reset_session_button_and_route(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    with TestClient(create_app(data_root=data_root)) as client:
        page = client.get("/settings")
        assert page.status_code == 200
        assert 'formaction="/api/settings/a/reset-session"' in page.text
        assert ">Reset<" in page.text

        history = HistoryStore(data_root / "history.sqlite3")
        session = SessionStore(data_root / "session.sqlite3")
        history.append(
            ConversationTurn(
                ModelSide.A,
                "q",
                "a",
                datetime.now(timezone.utc),
            )
        )
        session.set_vendor_session_id(ModelSide.A, "sess-a")

        response = client.post(
            "/api/settings/a/reset-session",
            data={"action": "reset_session"},
            follow_redirects=False,
        )
        assert response.status_code == 303
        assert response.headers["location"] == "/settings?session_reset=a"
        assert history.count(ModelSide.A) == 0
        assert session.get_vendor_session_id(ModelSide.A) is None

        notice = client.get("/settings?session_reset=a")
        assert "Started a new session for LLM A" in notice.text
