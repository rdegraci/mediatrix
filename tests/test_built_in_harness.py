"""Built-In coding harness selection and sandboxed tools."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from mediatrix.domain.coding_harness import CodingHarness
from mediatrix.infrastructure import built_in_harness as harness_mod
from mediatrix.infrastructure.built_in_harness import (
    harness_enabled,
    locate_under_cwd,
    openai_tool_schemas,
    require_cwd_for_harness,
    resolve_under_cwd,
    run_commands_enabled,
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


def test_tool_catalog_gates_write_and_run_tools() -> None:
    catalog = tool_catalog()
    assert set(catalog) == {
        "echo",
        "read_file",
        "list_dir",
        "search",
        "write_file",
        "mkdir",
        "str_replace",
        "run_command",
    }
    assert set(tool_catalog(write_files=False, run_commands=False)) == {
        "echo",
        "read_file",
        "list_dir",
        "search",
    }
    names = {
        schema["function"]["name"]
        for schema in openai_tool_schemas(write_files=False, run_commands=False)
    }
    assert names == {"echo", "read_file", "list_dir", "search"}
    assert write_files_enabled({"write_files": True}) is True
    assert write_files_enabled({"write_files": False}) is False
    assert run_commands_enabled({"run_commands": True}) is True
    assert run_commands_enabled({"run_commands": False}) is False


def test_resolve_under_cwd_blocks_escape(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    inside = resolve_under_cwd(str(root), "src/main.py")
    assert str(inside).startswith(str(root.resolve()))
    with pytest.raises(PermissionError):
        resolve_under_cwd(str(root), "../outside.txt")


def test_read_tools_follow_symlink_outside_cwd(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    outside_dir = tmp_path / "vault"
    outside_dir.mkdir()
    outside = outside_dir / "CURRENT_GAME_MECHANICS.md"
    outside.write_text("secret-from-outside\n", encoding="utf-8")
    link_file = root / "link.txt"
    link_file.symlink_to(outside)
    notes = root / "notes"
    notes.symlink_to(outside_dir)

    located = locate_under_cwd(str(root), "link.txt")
    assert located.name == "link.txt"
    assert located.is_symlink()
    with pytest.raises(PermissionError):
        resolve_under_cwd(str(root), "link.txt")
    with pytest.raises(PermissionError):
        resolve_under_cwd(str(root), "notes")

    read = run_tool_call(
        {"id": "1", "tool": "read_file", "args": {"path": "link.txt"}},
        cwd=str(root),
    )
    assert read["ok"] is True
    assert read["value"]["content"] == "secret-from-outside\n"
    assert Path(read["value"]["path"]).resolve() == outside.resolve()

    listed = run_tool_call(
        {"id": "2", "tool": "list_dir", "args": {"path": "notes"}},
        cwd=str(root),
    )
    assert listed["ok"] is True
    assert "CURRENT_GAME_MECHANICS.md" in listed["value"]

    nested = run_tool_call(
        {
            "id": "3",
            "tool": "read_file",
            "args": {"path": "notes/CURRENT_GAME_MECHANICS.md"},
        },
        cwd=str(root),
    )
    assert nested["ok"] is True
    assert nested["value"]["content"] == "secret-from-outside\n"

    searched = run_tool_call(
        {
            "id": "4",
            "tool": "search",
            "args": {"path": "notes", "query": "secret-from-outside"},
        },
        cwd=str(root),
    )
    assert searched["ok"] is True
    assert "secret-from-outside" in searched["value"]["matches"]

    with pytest.raises(PermissionError):
        locate_under_cwd(str(root), "../outside.txt")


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
    assert read["ok"] is True
    assert read["value"]["content"] == "hi\n"
    assert read["value"]["total_lines"] == 1

    made = run_tool_call(
        {"id": "4", "tool": "mkdir", "args": {"path": "src"}},
        cwd=str(root),
    )
    assert made["ok"] is True
    assert (root / "src").is_dir()


def test_read_file_window_and_invalid_offset(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    (root / "lines.txt").write_text("a\nb\nc\nd\n", encoding="utf-8")

    window = run_tool_call(
        {
            "id": "1",
            "tool": "read_file",
            "args": {"path": "lines.txt", "offset": "2", "limit": "2"},
        },
        cwd=str(root),
    )
    assert window["ok"] is True
    assert window["value"]["content"] == "b\nc\n"
    assert window["value"]["start_line"] == 2
    assert window["value"]["end_line"] == 3
    assert window["value"]["total_lines"] == 4

    bad = run_tool_call(
        {
            "id": "2",
            "tool": "read_file",
            "args": {"path": "lines.txt", "offset": "9"},
        },
        cwd=str(root),
    )
    assert bad["ok"] is False
    assert "offset" in bad["error"]["message"]


def test_str_replace_unique_and_replace_all(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    (root / "code.py").write_text("alpha\nbeta\nalpha\n", encoding="utf-8")

    multi = run_tool_call(
        {
            "id": "1",
            "tool": "str_replace",
            "args": {
                "path": "code.py",
                "old_string": "alpha",
                "new_string": "gamma",
            },
        },
        cwd=str(root),
    )
    assert multi["ok"] is False
    assert "2 times" in multi["error"]["message"]

    replaced = run_tool_call(
        {
            "id": "2",
            "tool": "str_replace",
            "args": {
                "path": "code.py",
                "old_string": "beta",
                "new_string": "delta",
            },
        },
        cwd=str(root),
    )
    assert replaced["ok"] is True
    assert replaced["value"]["replacements"] == 1
    assert (root / "code.py").read_text(encoding="utf-8") == "alpha\ndelta\nalpha\n"

    all_hits = run_tool_call(
        {
            "id": "3",
            "tool": "str_replace",
            "args": {
                "path": "code.py",
                "old_string": "alpha",
                "new_string": "gamma",
                "replace_all": "true",
            },
        },
        cwd=str(root),
    )
    assert all_hits["ok"] is True
    assert all_hits["value"]["replacements"] == 2
    assert (root / "code.py").read_text(encoding="utf-8") == "gamma\ndelta\ngamma\n"

    missing = run_tool_call(
        {
            "id": "4",
            "tool": "str_replace",
            "args": {
                "path": "code.py",
                "old_string": "missing",
                "new_string": "x",
            },
        },
        cwd=str(root),
    )
    assert missing["ok"] is False
    assert "0 occurrences" in missing["error"]["message"]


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
    (root / "x.txt").write_text("keep\n", encoding="utf-8")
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

    mkdir_denied = run_tool_call(
        {"id": "2", "tool": "mkdir", "args": {"path": "src"}},
        cwd=str(root),
        write_files=False,
    )
    assert mkdir_denied["ok"] is False
    assert mkdir_denied["error"]["code"] == "WriteFilesDisabled"

    replace_denied = run_tool_call(
        {
            "id": "3",
            "tool": "str_replace",
            "args": {
                "path": "x.txt",
                "old_string": "keep",
                "new_string": "gone",
            },
        },
        cwd=str(root),
        write_files=False,
    )
    assert replace_denied["ok"] is False
    assert replace_denied["error"]["code"] == "WriteFilesDisabled"


def test_run_command_allowlist_and_gate(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    root = tmp_path / "repo"
    root.mkdir()

    completed = MagicMock()
    completed.returncode = 0
    completed.stdout = "ok\n"
    completed.stderr = ""

    def fake_which(name: str) -> str | None:
        if name == "pytest":
            return "/usr/bin/pytest"
        return None

    def fake_run(argv, **kwargs):
        assert argv[0] == "/usr/bin/pytest"
        assert kwargs["cwd"] == str(root.resolve())
        assert kwargs["shell"] is False
        return completed

    monkeypatch.setattr(harness_mod.shutil, "which", fake_which)
    monkeypatch.setattr(harness_mod.subprocess, "run", fake_run)

    ok = run_tool_call(
        {
            "id": "1",
            "tool": "run_command",
            "args": {"argv": json.dumps(["pytest", "-q"])},
        },
        cwd=str(root),
        run_commands=True,
    )
    assert ok["ok"] is True
    assert ok["value"]["exit_code"] == 0
    assert ok["value"]["stdout"] == "ok\n"

    denied_gate = run_tool_call(
        {
            "id": "2",
            "tool": "run_command",
            "args": {"argv": json.dumps(["pytest", "-q"])},
        },
        cwd=str(root),
        run_commands=False,
    )
    assert denied_gate["ok"] is False
    assert denied_gate["error"]["code"] == "RunCommandsDisabled"

    denied_allowlist = run_tool_call(
        {
            "id": "3",
            "tool": "run_command",
            "args": {"argv": json.dumps(["rm", "-rf", "/"])},
        },
        cwd=str(root),
        run_commands=True,
    )
    assert denied_allowlist["ok"] is False
    assert "not allowlisted" in denied_allowlist["error"]["message"]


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
    assert CodingHarness.VENDOR.label == "Vendor"
    assert CodingHarness.from_value("Built-In") is CodingHarness.BUILT_IN
    assert CodingHarness.from_value("vendor") is CodingHarness.VENDOR
    assert CodingHarness.VENDOR.uses_vendor_cli is True
    assert CodingHarness.VENDOR.uses_tools is False
