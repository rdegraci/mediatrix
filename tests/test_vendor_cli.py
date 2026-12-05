"""Vendor harness CLI parsing and print-mode invocation."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from mediatrix.application.run_vendor_turn import run_vendor_turn
from mediatrix.domain.conversation_turn import ConversationTurn
from mediatrix.domain.model_side import ModelSide
from mediatrix.infrastructure.session_store import SessionStore
from mediatrix.infrastructure.vendor_cli import (
    VendorCliResult,
    parse_vendor_model,
    require_cwd_for_vendor,
    resolve_vendor_binary,
    run_vendor_cli,
    vendor_harness_enabled,
)


def test_parse_vendor_model() -> None:
    assert parse_vendor_model("agent").binary == "agent"
    assert parse_vendor_model("agent").vendor_model is None
    assert parse_vendor_model("agent:composer-2").vendor_model == "composer-2"
    assert parse_vendor_model("claude:sonnet").binary == "claude"
    with pytest.raises(ValueError, match="Unknown vendor CLI"):
        parse_vendor_model("gemini")
    with pytest.raises(ValueError, match="must not be empty"):
        parse_vendor_model("agent:")


def test_vendor_harness_enabled_and_cwd() -> None:
    assert vendor_harness_enabled({"harness": "vendor"}) is True
    assert vendor_harness_enabled({"harness": "built_in"}) is False
    assert vendor_harness_enabled({"provider": "xai", "harness": "none"}) is False
    assert require_cwd_for_vendor({"cwd": "/tmp/x"}) == "/tmp/x"
    with pytest.raises(RuntimeError, match="non-empty cwd"):
        require_cwd_for_vendor({"cwd": ""})


def test_resolve_vendor_binary_checks_local_bin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_home = tmp_path / "home"
    local_bin = fake_home / ".local" / "bin"
    local_bin.mkdir(parents=True)
    agent = local_bin / "agent"
    agent.write_text("#!/bin/sh\n", encoding="utf-8")
    agent.chmod(0o755)
    monkeypatch.setattr(
        "mediatrix.infrastructure.vendor_cli.Path.home",
        lambda: fake_home,
    )
    monkeypatch.setattr(
        "mediatrix.infrastructure.vendor_cli.shutil.which",
        lambda _name: None,
    )
    assert resolve_vendor_binary("agent") == str(agent.resolve())


def test_run_agent_starts_session(tmp_path: Path) -> None:
    calls: list[list[str]] = []

    def fake_which(name: str) -> str | None:
        return "/usr/bin/agent" if name == "agent" else None

    def fake_run(argv, **kwargs):
        calls.append(list(argv))
        prompt_path = Path(argv[argv.index("--prompt-file") + 1])
        assert prompt_path.read_text(encoding="utf-8") == "- do the thing"
        completed = MagicMock()
        completed.returncode = 0
        completed.stderr = ""
        completed.stdout = "hello from agent\n"
        return completed

    prompt = "- do the thing"
    result = run_vendor_cli(
        spec=parse_vendor_model("agent:composer-2"),
        cwd=str(tmp_path),
        prompt=prompt,
        session_id=None,
        runner=fake_run,
        which=fake_which,
    )
    assert result.text == "hello from agent"
    assert len(calls) == 1
    argv = calls[0]
    assert argv[0] == "/usr/bin/agent"
    assert "create-chat" not in argv
    assert "--workspace" not in argv
    assert "--trust" not in argv
    assert "--force" not in argv
    assert "--resume" not in argv
    assert argv[argv.index("--output-format") + 1] == "plain"
    assert argv[argv.index("--cwd") + 1] == str(tmp_path.resolve())
    assert "--always-approve" in argv
    assert argv[argv.index("--model") + 1] == "composer-2"
    session_id = argv[argv.index("--session-id") + 1]
    assert result.session_id == session_id
    uuid.UUID(session_id)
    prompt_path = Path(argv[argv.index("--prompt-file") + 1])
    assert prompt not in argv
    assert not prompt_path.exists()


def test_run_agent_reuses_session(tmp_path: Path) -> None:
    prompt_paths: list[Path] = []

    def fake_which(name: str) -> str | None:
        return "/usr/bin/agent" if name == "agent" else None

    def fake_run(argv, **kwargs):
        assert "create-chat" not in argv
        assert "--session-id" not in argv
        assert argv[argv.index("--resume") + 1] == "existing"
        assert argv[argv.index("--output-format") + 1] == "plain"
        assert "--cwd" in argv
        assert "--always-approve" in argv
        prompt_path = Path(argv[argv.index("--prompt-file") + 1])
        prompt_paths.append(prompt_path)
        assert prompt_path.read_text(encoding="utf-8") == "next"
        assert "next" not in argv
        completed = MagicMock()
        completed.returncode = 0
        completed.stdout = "continued\n"
        completed.stderr = ""
        return completed

    result = run_vendor_cli(
        spec=parse_vendor_model("agent"),
        cwd=str(tmp_path),
        prompt="next",
        session_id="existing",
        runner=fake_run,
        which=fake_which,
    )
    assert result.text == "continued"
    assert result.session_id == "existing"
    assert prompt_paths and not prompt_paths[0].exists()


def test_run_claude_json_captures_session(tmp_path: Path) -> None:
    def fake_which(name: str) -> str | None:
        return "/usr/bin/claude" if name == "claude" else None

    def fake_run(argv, **kwargs):
        assert "-p" in argv
        assert "--dangerously-skip-permissions" in argv
        assert "--output-format" in argv and "json" in argv
        completed = MagicMock()
        completed.returncode = 0
        completed.stderr = ""
        completed.stdout = json.dumps(
            {"result": "ok from claude", "session_id": "sess-1"}
        )
        return completed

    result = run_vendor_cli(
        spec=parse_vendor_model("claude"),
        cwd=str(tmp_path),
        prompt="hi",
        session_id=None,
        runner=fake_run,
        which=fake_which,
    )
    assert result.text == "ok from claude"
    assert result.session_id == "sess-1"


def test_run_codex_exec(tmp_path: Path) -> None:
    def fake_which(name: str) -> str | None:
        return "/usr/bin/codex" if name == "codex" else None

    def fake_run(argv, **kwargs):
        assert argv[1] == "exec"
        assert "-C" in argv
        completed = MagicMock()
        completed.returncode = 0
        completed.stdout = "codex says hi\nsession_id: codex-99\n"
        completed.stderr = ""
        return completed

    result = run_vendor_cli(
        spec=parse_vendor_model("codex"),
        cwd=str(tmp_path),
        prompt="hi",
        session_id=None,
        runner=fake_run,
        which=fake_which,
    )
    assert "codex says hi" in result.text
    assert result.session_id == "codex-99"


def test_run_vendor_turn_persists_session(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store = SessionStore(tmp_path / "session.sqlite3")
    settings = {
        "role_label": "Developer",
        "description": "",
        "system_prompt": "Ship it.",
        "provider": "openai",
        "model": "agent",
        "cwd": str(tmp_path),
        "harness": "vendor",
        "write_files": False,
        "run_commands": False,
        "generation_parameters": {},
        "capability_flags": {
            "has_source_code_access": True,
            "can_use_tools": True,
        },
        "response_display": "final_result_only",
    }

    prior = ConversationTurn(
        side=ModelSide.B,
        submission="older ask",
        reply="older answer",
        created_at=datetime(2026, 12, 4, tzinfo=timezone.utc),
    )

    def fake_run_vendor_cli(**kwargs):
        from mediatrix.infrastructure.vendor_cli import VendorCliResult

        assert kwargs["session_id"] is None
        prompt = kwargs["prompt"]
        assert "Ship it." in prompt
        assert "older ask" in prompt
        assert "older answer" in prompt
        assert prompt.endswith("implement feature")
        return VendorCliResult(
            text="done",
            session_id="chat-1",
            argv=("agent", "-p"),
            exit_code=0,
            stderr="",
        )

    monkeypatch.setattr(
        "mediatrix.application.run_vendor_turn.run_vendor_cli",
        fake_run_vendor_cli,
    )
    reply, events = run_vendor_turn(
        side=ModelSide.B,
        settings=settings,
        history=(prior,),
        composed_user_text="implement feature",
        session_store=store,
    )
    assert reply == "done"
    assert store.get_vendor_session_id(ModelSide.B) == "chat-1"
    assert events[-1].kind.value == "done"

    def fake_resume(**kwargs):
        from mediatrix.infrastructure.vendor_cli import VendorCliResult

        assert kwargs["session_id"] == "chat-1"
        assert kwargs["prompt"] == "follow up"
        return VendorCliResult(
            text="again",
            session_id="chat-1",
            argv=("agent", "-p"),
            exit_code=0,
            stderr="",
        )

    monkeypatch.setattr(
        "mediatrix.application.run_vendor_turn.run_vendor_cli",
        fake_resume,
    )
    reply2, _ = run_vendor_turn(
        side=ModelSide.B,
        settings=settings,
        history=(prior,),
        composed_user_text="follow up",
        session_store=store,
    )
    assert reply2 == "again"


def test_nonzero_exit_with_stdout_is_an_error(tmp_path: Path) -> None:
    prompt_paths: list[Path] = []

    def fake_which(name: str) -> str | None:
        return f"/usr/bin/{name}"

    def fake_run(argv, **kwargs):
        if "--prompt-file" in argv:
            prompt_paths.append(Path(argv[argv.index("--prompt-file") + 1]))
        completed = MagicMock()
        completed.returncode = 2
        completed.stdout = "partial answer\n"
        completed.stderr = "tool crashed"
        return completed

    for model in ("agent", "claude", "codex"):
        with pytest.raises(RuntimeError, match=rf"{model} failed \(exit 2\): tool crashed"):
            run_vendor_cli(
                spec=parse_vendor_model(model),
                cwd=str(tmp_path),
                prompt="do the thing",
                session_id=None,
                runner=fake_run,
                which=fake_which,
            )
    assert prompt_paths and not prompt_paths[0].exists()


def test_nonzero_exit_uses_stdout_when_stderr_is_empty(tmp_path: Path) -> None:
    def fake_which(name: str) -> str | None:
        return "/usr/bin/agent"

    def fake_run(argv, **kwargs):
        completed = MagicMock()
        completed.returncode = 1
        completed.stdout = "partial answer\n"
        completed.stderr = ""
        return completed

    with pytest.raises(RuntimeError, match=r"agent failed \(exit 1\): partial answer"):
        run_vendor_cli(
            spec=parse_vendor_model("agent"),
            cwd=str(tmp_path),
            prompt="do the thing",
            session_id=None,
            runner=fake_run,
            which=fake_which,
        )


def test_failed_vendor_turn_does_not_save_session(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = SessionStore(tmp_path / "session.sqlite3")
    settings = {
        "role_label": "Developer",
        "description": "",
        "system_prompt": "Ship it.",
        "provider": "openai",
        "model": "agent",
        "cwd": str(tmp_path),
        "harness": "vendor",
        "write_files": False,
        "run_commands": False,
        "generation_parameters": {},
        "capability_flags": {},
        "response_display": "final_result_only",
    }

    def fake_run_vendor_cli(**kwargs):
        return VendorCliResult(
            text="partial answer",
            session_id="chat-failed",
            argv=("agent", "-p"),
            exit_code=1,
            stderr="tool crashed",
        )

    monkeypatch.setattr(
        "mediatrix.application.run_vendor_turn.run_vendor_cli",
        fake_run_vendor_cli,
    )
    with pytest.raises(RuntimeError, match=r"agent failed \(exit 1\): tool crashed"):
        run_vendor_turn(
            side=ModelSide.B,
            settings=settings,
            history=(),
            composed_user_text="implement feature",
            session_store=store,
        )
    assert store.get_vendor_session_id(ModelSide.B) is None
