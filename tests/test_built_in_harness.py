"""Built-In coding harness selection and sandboxed tools."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import pytest

from mediatrix.domain.coding_harness import CodingHarness
from mediatrix.infrastructure import built_in_harness as harness_mod
from mediatrix.infrastructure.built_in_harness import (
    harness_enabled,
    openai_tool_schemas,
    require_cwd_for_harness,
    resolve_under_cwd,
    run_tool_call,
    tool_catalog,
    write_files_enabled,
)


def test_harness_enabled_from_settings() -> None:
    assert harness_enabled({"harness": "built_in"}) is True
    assert harness_enabled({"harness": "none"}) is False
    assert harness_enabled({}) is False


def test_require_cwd_for_harness() -> None:
    assert require_cwd_for_harness({"cwd": "/tmp/x"}) == "/tmp/x"
    with pytest.raises(RuntimeError, match="non-empty cwd"):
        require_cwd_for_harness({"cwd": ""})


def test_tool_catalog_includes_write_tools() -> None:
    catalog = tool_catalog()
    assert set(catalog) == {
        "echo",
        "read_file",
        "list_dir",
        "search",
        "write_file",
        "mkdir",
    }
    assert set(tool_catalog(write_files=False)) == {
        "echo",
        "read_file",
        "list_dir",
        "search",
    }
    names = {schema["function"]["name"] for schema in openai_tool_schemas(write_files=False)}
    assert names == {"echo", "read_file", "list_dir", "search"}
    assert write_files_enabled({"write_files": True}) is True
    assert write_files_enabled({"write_files": False}) is False


def test_resolve_under_cwd_blocks_escape(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    inside = resolve_under_cwd(str(root), "src/main.py")
    assert str(inside).startswith(str(root.resolve()))
    with pytest.raises(PermissionError):
        resolve_under_cwd(str(root), "../outside.txt")


def test_run_tool_call_list_read_write_mkdir(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    listed = run_tool_call(
        {"id": "1", "tool": "list_dir", "args": {"path": "."}},
        cwd=str(root),
    )
    assert listed["ok"] is True

    written = run_tool_call(
        {
            "id": "2",
            "tool": "write_file",
            "args": {"path": "hello.txt", "content": "hi\n"},
        },
        cwd=str(root),
    )
    assert written["ok"] is True
    assert (root / "hello.txt").read_text(encoding="utf-8") == "hi\n"

    read = run_tool_call(
        {"id": "3", "tool": "read_file", "args": {"path": "hello.txt"}},
        cwd=str(root),
    )
    assert read == {"id": "3", "ok": True, "value": "hi\n"}

    made = run_tool_call(
        {"id": "4", "tool": "mkdir", "args": {"path": "src"}},
        cwd=str(root),
    )
    assert made["ok"] is True
    assert (root / "src").is_dir()


def test_write_escape_rejected(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    result = run_tool_call(
        {
            "id": "1",
            "tool": "write_file",
            "args": {"path": "../escape.txt", "content": "nope"},
        },
        cwd=str(root),
    )
    assert result["ok"] is False
    assert result["error"]["code"] == "ToolFailure"


def test_write_tools_blocked_when_write_files_off(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    denied = run_tool_call(
        {
            "id": "1",
            "tool": "write_file",
            "args": {"path": "x.txt", "content": "no"},
        },
        cwd=str(root),
        write_files=False,
    )
    assert denied["ok"] is False
    assert denied["error"]["code"] == "WriteFilesDisabled"
    assert not (root / "x.txt").exists()

    mkdir_denied = run_tool_call(
        {"id": "2", "tool": "mkdir", "args": {"path": "src"}},
        cwd=str(root),
        write_files=False,
    )
    assert mkdir_denied["ok"] is False
    assert mkdir_denied["error"]["code"] == "WriteFilesDisabled"


def test_disk_tools_require_cwd() -> None:
    result = run_tool_call(
        {"id": "1", "tool": "list_dir", "args": {"path": "."}},
        cwd="",
    )
    assert result["ok"] is False
    assert result["error"]["code"] == "ToolFailure"


def test_search_prefers_rg(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    (root / "a.txt").write_text("needle here\n", encoding="utf-8")

    monkeypatch.setattr(harness_mod.shutil, "which", lambda name: "/usr/bin/rg" if name == "rg" else None)

    completed = MagicMock()
    completed.returncode = 0
    completed.stdout = f"{root / 'a.txt'}:1:needle here\n"
    completed.stderr = ""

    def fake_run(argv, **kwargs):
        assert argv[0] == "rg"
        assert str(root) in argv
        return completed

    monkeypatch.setattr(harness_mod.subprocess, "run", fake_run)
    result = run_tool_call(
        {"id": "1", "tool": "search", "args": {"path": ".", "query": "needle"}},
        cwd=str(root),
    )
    assert result["ok"] is True
    assert result["value"]["backend"] == "rg"
    assert "needle" in result["value"]["matches"]


def test_search_falls_back_to_grep(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    (root / "a.txt").write_text("needle here\n", encoding="utf-8")

    monkeypatch.setattr(
        harness_mod.shutil,
        "which",
        lambda name: "/usr/bin/grep" if name == "grep" else None,
    )

    completed = MagicMock()
    completed.returncode = 0
    completed.stdout = f"{root / 'a.txt'}:1:needle here\n"
    completed.stderr = ""

    def fake_run(argv, **kwargs):
        assert argv[0] == "grep"
        return completed

    monkeypatch.setattr(harness_mod.subprocess, "run", fake_run)
    result = run_tool_call(
        {"id": "1", "tool": "search", "args": {"path": ".", "query": "needle"}},
        cwd=str(root),
    )
    assert result["ok"] is True
    assert result["value"]["backend"] == "grep"


def test_coding_harness_labels() -> None:
    assert CodingHarness.BUILT_IN.label == "Built-In"
    assert CodingHarness.NONE.label == "None"
    assert CodingHarness.from_value("Built-In") is CodingHarness.BUILT_IN
