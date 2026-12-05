"""Focused tests for Explicit Send to A and Send to B."""

from __future__ import annotations

import asyncio
import threading
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

from mediatrix.application._send_support import (
    configure_artifact_store,
    configure_history_store,
    configure_model_caller,
    configure_session_store,
)
from mediatrix.application._settings_support import configure_settings_store
from mediatrix.application.record_last_sent import record_last_sent
from mediatrix.application.save_settings import save_settings
from mediatrix.application.send_to_a import send_to_a
from mediatrix.application.send_to_b import send_to_b
from mediatrix.domain.compose_mode import ComposeMode
from mediatrix.domain.conversation_turn import ConversationTurn
from mediatrix.domain.generation_status import (
    DuplicateSubmissionError,
    GenerationPhase,
    get_generation_status,
    reset_generation_statuses,
)
from mediatrix.domain.mediation_message import MediationMessage
from mediatrix.domain.model_side import ModelSide
from mediatrix.domain.send_direction import SendDirection
from mediatrix.domain.working_artifact import WorkingArtifact
from mediatrix.infrastructure.artifact_store import ArtifactStore
from mediatrix.infrastructure.history_store import HistoryStore
from mediatrix.infrastructure.openai_compatible import PreparedChatRequest
from mediatrix.infrastructure.session_store import SessionStore
from mediatrix.infrastructure.settings_store import SettingsStore
from mediatrix.infrastructure.stream_buffer import StreamEvent
from mediatrix.user_interface.last_sent_label import LastSentLabel
from mediatrix.user_interface.send_to_a_button import SendToAButton
from mediatrix.user_interface.send_to_b_button import SendToBButton


@pytest.fixture(autouse=True)
def _reset_generation() -> Iterator[None]:
    reset_generation_statuses()
    yield
    reset_generation_statuses()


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


def _settings(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "role_label": "Developer",
        "description": "Implements",
        "system_prompt": "Be precise.",
        "model": "gpt-test",
        "generation_parameters": {"temperature": 0.1, "max_tokens": 128},
        "capability_flags": {
            "has_source_code_access": False,
            "can_use_tools": False,
        },
        "response_display": "final_result_only",
    }
    payload.update(overrides)
    return payload


def _seed_both_sides(stores: dict[str, Any]) -> None:
    save_settings(ModelSide.A, _settings(role_label="Architect / Critic", model="model-a"))
    save_settings(ModelSide.B, _settings(role_label="Developer", model="model-b"))
    stores["artifacts"].put(ModelSide.A, "saved A artifact")
    stores["artifacts"].put(ModelSide.B, "saved B artifact")


@pytest.mark.asyncio
async def test_send_to_b_uses_left_panel_and_updates_only_b(
    stores: dict[str, Any],
) -> None:
    _seed_both_sides(stores)
    captured: list[PreparedChatRequest] = []

    async def caller(prepared: PreparedChatRequest) -> str:
        captured.append(prepared)
        return "reply from B"

    result = await send_to_b(
        WorkingArtifact(side=ModelSide.A, text="left panel text"),
        MediationMessage("please implement"),
        ComposeMode.APPEND,
        settings_store=stores["settings"],
        history_store=stores["history"],
        artifact_store=stores["artifacts"],
        session_store=stores["session"],
        model_caller=caller,
    )

    assert result.side is ModelSide.B
    assert result.text == "reply from B"
    assert stores["artifacts"].get(ModelSide.B) == "reply from B"
    assert stores["artifacts"].get(ModelSide.A) == "saved A artifact"
    assert len(stores["history"].list_turns(ModelSide.B)) == 1
    assert stores["history"].list_turns(ModelSide.A) == []
    assert stores["session"].get_last_sent(ModelSide.B) is not None
    assert stores["session"].get_last_sent(ModelSide.A) is None
    assert captured[0].model == "model-b"
    user_content = captured[0].messages[-1]["content"]
    assert "left panel text" in user_content
    assert "please implement" in user_content
    assert get_generation_status(ModelSide.B).phase is GenerationPhase.COMPLETED


@pytest.mark.asyncio
async def test_send_to_a_uses_right_panel_and_updates_only_a(
    stores: dict[str, Any],
) -> None:
    _seed_both_sides(stores)

    async def caller(prepared: PreparedChatRequest) -> str:
        assert prepared.model == "model-a"
        return "reply from A"

    result = await send_to_a(
        WorkingArtifact(side=ModelSide.B, text="right panel text"),
        "review this",
        ComposeMode.PREPEND,
        settings_store=stores["settings"],
        history_store=stores["history"],
        artifact_store=stores["artifacts"],
        session_store=stores["session"],
        model_caller=caller,
    )

    assert result.side is ModelSide.A
    assert result.text == "reply from A"
    assert stores["artifacts"].get(ModelSide.A) == "reply from A"
    assert stores["artifacts"].get(ModelSide.B) == "saved B artifact"
    assert len(stores["history"].list_turns(ModelSide.A)) == 1
    assert stores["history"].list_turns(ModelSide.B) == []
    assert stores["session"].get_last_sent(ModelSide.A) is not None
    assert stores["session"].get_last_sent(ModelSide.B) is None


@pytest.mark.asyncio
async def test_unsaved_source_edits_are_used_not_persisted_source(
    stores: dict[str, Any],
) -> None:
    _seed_both_sides(stores)
    stores["artifacts"].put(ModelSide.A, "stale saved left text")
    seen: list[str] = []

    async def caller(prepared: PreparedChatRequest) -> str:
        seen.append(str(prepared.messages[-1]["content"]))
        return "ok"

    await send_to_b(
        WorkingArtifact(side=ModelSide.A, text="unsaved live edit"),
        "",
        ComposeMode.APPEND,
        settings_store=stores["settings"],
        history_store=stores["history"],
        artifact_store=stores["artifacts"],
        session_store=stores["session"],
        model_caller=caller,
    )

    assert seen == ["unsaved live edit"]
    # Source panel is not auto-saved by Send; only the target artifact changes.
    assert stores["artifacts"].get(ModelSide.A) == "stale saved left text"
    assert stores["artifacts"].get(ModelSide.B) == "ok"


@pytest.mark.asyncio
async def test_fresh_target_settings_loaded_on_each_send(
    stores: dict[str, Any],
) -> None:
    _seed_both_sides(stores)
    load_count = {"n": 0}
    models_seen: list[str] = []

    def loader(side: ModelSide) -> dict[str, object]:
        load_count["n"] += 1
        assert side is ModelSide.B
        return _settings(model=f"fresh-model-{load_count['n']}")

    async def caller(prepared: PreparedChatRequest) -> str:
        models_seen.append(prepared.model)
        return f"r{len(models_seen)}"

    await send_to_b(
        WorkingArtifact(side=ModelSide.A, text="one"),
        "",
        ComposeMode.APPEND,
        settings_loader=loader,
        history_store=stores["history"],
        artifact_store=stores["artifacts"],
        session_store=stores["session"],
        model_caller=caller,
    )
    reset_generation_statuses()
    await send_to_b(
        WorkingArtifact(side=ModelSide.A, text="two"),
        "",
        ComposeMode.APPEND,
        settings_loader=loader,
        history_store=stores["history"],
        artifact_store=stores["artifacts"],
        session_store=stores["session"],
        model_caller=caller,
    )

    assert load_count["n"] == 2
    assert models_seen == ["fresh-model-1", "fresh-model-2"]


@pytest.mark.asyncio
async def test_only_target_conversation_context_is_included(
    stores: dict[str, Any],
) -> None:
    _seed_both_sides(stores)
    now = datetime.now(timezone.utc)
    stores["history"].append(
        ConversationTurn(
            side=ModelSide.A,
            submission="A only user",
            reply="A only assistant",
            created_at=now,
        )
    )
    stores["history"].append(
        ConversationTurn(
            side=ModelSide.B,
            submission="B prior user",
            reply="B prior assistant",
            created_at=now,
        )
    )
    captured: list[PreparedChatRequest] = []

    async def caller(prepared: PreparedChatRequest) -> str:
        captured.append(prepared)
        return "B new reply"

    await send_to_b(
        WorkingArtifact(side=ModelSide.A, text="next"),
        "go",
        ComposeMode.APPEND,
        settings_store=stores["settings"],
        history_store=stores["history"],
        artifact_store=stores["artifacts"],
        session_store=stores["session"],
        model_caller=caller,
    )

    contents = [str(m["content"]) for m in captured[0].messages]
    assert "B prior user" in contents
    assert "B prior assistant" in contents
    assert "A only user" not in contents
    assert "A only assistant" not in contents
    assert len(stores["history"].list_turns(ModelSide.B)) == 2
    assert len(stores["history"].list_turns(ModelSide.A)) == 1


@pytest.mark.asyncio
async def test_independent_concurrent_sends_to_a_and_b(
    stores: dict[str, Any],
) -> None:
    _seed_both_sides(stores)
    started = asyncio.Event()
    release = asyncio.Event()
    in_flight = {"count": 0, "max": 0}

    async def slow_caller(prepared: PreparedChatRequest) -> str:
        in_flight["count"] += 1
        in_flight["max"] = max(in_flight["max"], in_flight["count"])
        started.set()
        await release.wait()
        in_flight["count"] -= 1
        return f"done-{prepared.model}"

    task_a = asyncio.create_task(
        send_to_a(
            WorkingArtifact(side=ModelSide.B, text="from B"),
            "",
            ComposeMode.APPEND,
            settings_store=stores["settings"],
            history_store=stores["history"],
            artifact_store=stores["artifacts"],
            session_store=stores["session"],
            model_caller=slow_caller,
        )
    )
    await started.wait()
    started.clear()
    task_b = asyncio.create_task(
        send_to_b(
            WorkingArtifact(side=ModelSide.A, text="from A"),
            "",
            ComposeMode.APPEND,
            settings_store=stores["settings"],
            history_store=stores["history"],
            artifact_store=stores["artifacts"],
            session_store=stores["session"],
            model_caller=slow_caller,
        )
    )
    await started.wait()
    assert get_generation_status(ModelSide.A).is_generating
    assert get_generation_status(ModelSide.B).is_generating
    release.set()
    result_a, result_b = await asyncio.gather(task_a, task_b)

    assert in_flight["max"] == 2
    assert result_a.text == "done-model-a"
    assert result_b.text == "done-model-b"
    assert stores["artifacts"].get(ModelSide.A) == "done-model-a"
    assert stores["artifacts"].get(ModelSide.B) == "done-model-b"


@pytest.mark.asyncio
async def test_duplicate_submission_to_same_target_is_blocked(
    stores: dict[str, Any],
) -> None:
    _seed_both_sides(stores)
    started = asyncio.Event()
    release = asyncio.Event()

    async def slow_caller(prepared: PreparedChatRequest) -> str:
        started.set()
        await release.wait()
        return "first"

    first = asyncio.create_task(
        send_to_a(
            WorkingArtifact(side=ModelSide.B, text="one"),
            "",
            ComposeMode.APPEND,
            settings_store=stores["settings"],
            history_store=stores["history"],
            artifact_store=stores["artifacts"],
            session_store=stores["session"],
            model_caller=slow_caller,
        )
    )
    await started.wait()

    with pytest.raises(DuplicateSubmissionError):
        await send_to_a(
            WorkingArtifact(side=ModelSide.B, text="two"),
            "",
            ComposeMode.APPEND,
            settings_store=stores["settings"],
            history_store=stores["history"],
            artifact_store=stores["artifacts"],
            session_store=stores["session"],
            model_caller=slow_caller,
        )

    release.set()
    assert (await first).text == "first"
    assert len(stores["history"].list_turns(ModelSide.A)) == 1


@pytest.mark.asyncio
async def test_failure_clears_generating_without_replacing_or_recording_turn(
    stores: dict[str, Any],
) -> None:
    _seed_both_sides(stores)
    stores["artifacts"].put(ModelSide.A, "keep prior A")

    async def boom(_prepared: PreparedChatRequest) -> str:
        raise RuntimeError("model unavailable")

    with pytest.raises(RuntimeError, match="model unavailable"):
        await send_to_a(
            WorkingArtifact(side=ModelSide.B, text="src"),
            "",
            ComposeMode.APPEND,
            settings_store=stores["settings"],
            history_store=stores["history"],
            artifact_store=stores["artifacts"],
            session_store=stores["session"],
            model_caller=boom,
        )

    status = get_generation_status(ModelSide.A)
    assert status.is_generating is False
    assert status.phase is GenerationPhase.FAILED
    assert status.final_reply is None
    assert stores["artifacts"].get(ModelSide.A) == "keep prior A"
    assert stores["history"].list_turns(ModelSide.A) == []
    # Last-sent is recorded on submission even when the call fails.
    assert stores["session"].get_last_sent(ModelSide.A) is not None


def test_send_direction_source_and_target() -> None:
    assert SendDirection.TO_A.source is ModelSide.B
    assert SendDirection.TO_A.target is ModelSide.A
    assert SendDirection.TO_B.source is ModelSide.A
    assert SendDirection.TO_B.target is ModelSide.B


def test_buttons_capture_unsaved_panel_text() -> None:
    a_payload = SendToAButton().build_request(
        source_text="live B edit",
        instruction="check",
        compose_mode="prepend",
    )
    b_payload = SendToBButton().build_request(
        source_text="live A edit",
        instruction="build",
        compose_mode=ComposeMode.APPEND,
    )
    assert a_payload["source_text"] == "live B edit"
    assert a_payload["compose_mode"] == "prepend"
    assert SendToAButton().path == "/api/send/a"
    assert b_payload["source_text"] == "live A edit"
    assert SendToBButton().path == "/api/send/b"


def test_last_sent_label_and_record(stores: dict[str, Any]) -> None:
    stamp = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)
    record_last_sent(ModelSide.B, stamp, store=stores["session"])
    label = LastSentLabel(ModelSide.B, store=stores["session"])
    assert label.sent_at() == stamp
    assert "2026-11-30" in label.format(stamp)
    relative = label.format(
        stamp,
        relative=True,
        now=stamp + timedelta(minutes=5),
    )
    assert relative == "Last sent: 5m ago"
    assert LastSentLabel(ModelSide.A, store=stores["session"]).format() == (
        "Last sent: never"
    )
    assert label.is_most_recent() is True
    assert LastSentLabel(ModelSide.A, store=stores["session"]).is_most_recent() is False
    html_b = label.render()
    assert "last-sent-latest" in html_b
    assert 'data-latest="true"' in html_b
    html_a = LastSentLabel(ModelSide.A, store=stores["session"]).render()
    assert "last-sent-latest" not in html_a
    assert 'data-latest="false"' in html_a
    later = stamp + timedelta(minutes=1)
    record_last_sent(ModelSide.A, later, store=stores["session"])
    assert LastSentLabel(ModelSide.A, store=stores["session"]).is_most_recent() is True
    assert LastSentLabel(ModelSide.B, store=stores["session"]).is_most_recent() is False


async def _assert_turn_yields_the_loop(
    monkeypatch: pytest.MonkeyPatch,
    turn_name: str,
    send_call,
) -> None:
    started = threading.Event()
    release = threading.Event()
    loop_ran = asyncio.Event()

    def blocking_turn(**kwargs):
        started.set()
        if not release.wait(timeout=2):
            raise TimeoutError("event loop stayed blocked during the turn")
        return "off-loop reply", [
            StreamEvent.answer("off-loop reply"),
            StreamEvent.done(),
        ]

    monkeypatch.setattr(
        f"mediatrix.application._send_execution.{turn_name}",
        blocking_turn,
    )

    async def watcher() -> None:
        for _ in range(100):
            if started.is_set():
                loop_ran.set()
                release.set()
                return
            await asyncio.sleep(0.01)
        raise TimeoutError("turn did not start")

    watch = asyncio.create_task(watcher())
    result = await send_call()
    await watch
    assert loop_ran.is_set()
    assert result.text == "off-loop reply"


@pytest.mark.asyncio
async def test_vendor_send_yields_the_event_loop(
    stores: dict[str, Any], monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    save_settings(
        ModelSide.B,
        _settings(model="agent", harness="vendor", cwd=str(tmp_path)),
        store=stores["settings"],
    )
    await _assert_turn_yields_the_loop(
        monkeypatch,
        "run_vendor_turn",
        lambda: send_to_b(
            WorkingArtifact(side=ModelSide.A, text="left panel"),
            "go",
            ComposeMode.APPEND,
            settings_store=stores["settings"],
            history_store=stores["history"],
            artifact_store=stores["artifacts"],
            session_store=stores["session"],
        ),
    )


@pytest.mark.asyncio
async def test_harness_send_yields_the_event_loop(
    stores: dict[str, Any], monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    save_settings(
        ModelSide.A,
        _settings(model="gpt-test", harness="built_in", cwd=str(tmp_path)),
        store=stores["settings"],
    )
    await _assert_turn_yields_the_loop(
        monkeypatch,
        "run_harness_turn",
        lambda: send_to_a(
            WorkingArtifact(side=ModelSide.B, text="right panel"),
            "go",
            ComposeMode.APPEND,
            settings_store=stores["settings"],
            history_store=stores["history"],
            artifact_store=stores["artifacts"],
            session_store=stores["session"],
        ),
    )


def test_session_store_persists_across_reopen(tmp_path: Path) -> None:
    path = tmp_path / "session.sqlite3"
    store = SessionStore(path)
    stamp = datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc)
    store.set_last_sent(ModelSide.A, stamp)
    store.close()
    reopened = SessionStore(path)
    assert reopened.get_last_sent(ModelSide.A) == stamp
    assert reopened.get_last_sent(ModelSide.B) is None
