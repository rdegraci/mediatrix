"""Built-in coding harness tools, sandboxed to a side's cwd when set."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from mediatrix.domain.coding_harness import CodingHarness

MAX_READ_BYTES = 100_000
MAX_WRITE_BYTES = 100_000
MAX_SEARCH_BYTES = 50_000
MAX_SEARCH_LINES = 200
MAX_COMMAND_OUTPUT_BYTES = 50_000
COMMAND_TIMEOUT_SECONDS = 60

# Required keys → type label; optional keys listed separately.
_TOOL_REQUIRED: dict[str, dict[str, str]] = {
    "echo": {"text": "string"},
    "read_file": {"path": "string"},
    "list_dir": {"path": "string"},
    "search": {"path": "string", "query": "string"},
    "write_file": {"path": "string", "content": "string"},
    "mkdir": {"path": "string"},
    "str_replace": {
        "path": "string",
        "old_string": "string",
        "new_string": "string",
    },
    "run_command": {"argv": "string"},
}

_TOOL_OPTIONAL: dict[str, dict[str, str]] = {
    "read_file": {"offset": "string", "limit": "string"},
    "str_replace": {"replace_all": "string"},
}

_WRITE_TOOLS = frozenset({"write_file", "mkdir", "str_replace"})
_RUN_TOOLS = frozenset({"run_command"})

_DIRECT_COMMANDS = frozenset(
    {"pytest", "ruff", "mypy", "pyright", "tsc", "make"}
)
_PYTHON_MODULES = frozenset(
    {"pytest", "ruff", "mypy", "pyright", "unittest"}
)
_NPM_SCRIPT_RE = re.compile(r"^[a-zA-Z0-9:_-]+$")


def harness_enabled(settings: Mapping[str, Any] | None) -> bool:
    """Return True when Settings select the Built-In harness."""
    if not settings:
        return False
    try:
        return CodingHarness.from_value(settings.get("harness", "none")).uses_tools
    except ValueError:
        return False


def require_cwd_for_harness(settings: Mapping[str, Any]) -> str:
    """Return cwd for Built-In harness or raise if missing."""
    cwd = str(settings.get("cwd", "") or "").strip()
    if not cwd:
        raise RuntimeError(
            "Built-In harness requires a non-empty cwd. "
            "Set Working directory in Settings, or switch Harness to None."
        )
    return cwd


def write_files_enabled(settings: Mapping[str, Any] | None) -> bool:
    """Return True when Settings allow write_file/mkdir/str_replace tools."""
    if not settings:
        return False
    return bool(settings.get("write_files"))


def run_commands_enabled(settings: Mapping[str, Any] | None) -> bool:
    """Return True when Settings allow the allowlisted run_command tool."""
    if not settings:
        return False
    return bool(settings.get("run_commands"))


def tool_catalog(
    *,
    write_files: bool = True,
    run_commands: bool = True,
) -> dict[str, dict[str, str]]:
    """Return the built-in tool name → required-arg contract map."""
    catalog: dict[str, dict[str, str]] = {}
    for name, contract in _TOOL_REQUIRED.items():
        if name in _WRITE_TOOLS and not write_files:
            continue
        if name in _RUN_TOOLS and not run_commands:
            continue
        catalog[name] = contract.copy()
    return catalog


def openai_tool_schemas(
    *,
    write_files: bool = True,
    run_commands: bool = True,
) -> list[dict[str, Any]]:
    """OpenAI-compatible tools array for Chat Completions."""
    schemas: list[dict[str, Any]] = []
    for name, required in tool_catalog(
        write_files=write_files, run_commands=run_commands
    ).items():
        optional = _TOOL_OPTIONAL.get(name, {})
        properties = {
            key: {
                "type": "string",
                "description": _arg_description(name, key),
            }
            for key in list(required) + list(optional)
        }
        schemas.append(
            {
                "type": "function",
                "function": {
                    "name": name,
                    "description": _tool_description(name),
                    "parameters": {
                        "type": "object",
                        "properties": properties,
                        "required": list(required.keys()),
                    },
                },
            }
        )
    return schemas


def harness_system_note(
    *,
    cwd: str,
    write_files: bool = True,
    run_commands: bool = False,
) -> str:
    """Standing note injected when Built-In harness is selected."""
    tools = ", ".join(
        sorted(tool_catalog(write_files=write_files, run_commands=run_commands))
    )
    workflow = (
        "Prefer read_file (optionally with offset/limit) and search to locate "
        "code, str_replace for surgical edits, write_file for new files, and "
        "run_command to verify with allowlisted checks."
    )
    if cwd.strip():
        parts = [
            "Harness: Built-In coding harness is enabled. "
            f"Available tools: {tools}. "
            f"Filesystem tools are limited to cwd {cwd}. "
            "read_file, list_dir, and search follow symlinks even when the "
            "target is outside cwd; write tools do not."
        ]
        if write_files:
            parts.append("Write tools are enabled.")
        else:
            parts.append("Write tools are disabled.")
        if run_commands:
            parts.append("Allowlisted run_command is enabled.")
        else:
            parts.append("run_command is disabled.")
        parts.append(workflow)
        return " ".join(parts)
    return (
        "Harness: Built-In coding harness is enabled, but cwd is empty so "
        "disk tools must not assume filesystem access. "
        f"Available tools: {tools}."
    )


def _cwd_root(cwd: str) -> Path:
    return Path(cwd).expanduser().resolve(strict=False)


def locate_under_cwd(cwd: str, path: str) -> Path:
    """Locate ``path`` under ``cwd`` without requiring symlink targets stay inside.

    Lexical ``..`` escapes and absolute paths outside cwd are still rejected.
    The returned path may be a symlink whose target is outside cwd.
    """
    root = _cwd_root(cwd)
    candidate = Path(path).expanduser()
    if not candidate.is_absolute():
        candidate = root / candidate
    normalized = Path(os.path.normpath(str(candidate)))
    try:
        normalized.relative_to(root)
    except ValueError as exc:
        raise PermissionError(
            f"Path {path!r} is outside harness cwd {cwd}"
        ) from exc
    return normalized


def resolve_for_read(cwd: str, path: str) -> Path:
    """Locate under cwd, then follow symlinks (target may be outside cwd)."""
    return locate_under_cwd(cwd, path).resolve(strict=False)


def resolve_under_cwd(cwd: str, path: str) -> Path:
    """Resolve ``path`` under ``cwd``; reject escapes outside the sandbox."""
    root = _cwd_root(cwd)
    resolved = resolve_for_read(cwd, path)
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise PermissionError(
            f"Path {path!r} is outside harness cwd {cwd}"
        ) from exc
    return resolved


def run_tool_call(
    call: dict[str, Any],
    *,
    cwd: str,
    write_files: bool = True,
    run_commands: bool = True,
) -> dict[str, Any]:
    """Execute one harness tool call, sandboxed when cwd is set."""
    call_id = call.get("id")
    name = call.get("tool") or call.get("name")
    if not isinstance(name, str) or name not in _TOOL_REQUIRED:
        return _error(call_id, "UnknownTool", f"Unknown tool: {name!r}")
    if name in _WRITE_TOOLS and not write_files:
        return _error(
            call_id,
            "WriteFilesDisabled",
            f"Tool {name!r} requires Write Files to be enabled in Settings",
        )
    if name in _RUN_TOOLS and not run_commands:
        return _error(
            call_id,
            "RunCommandsDisabled",
            f"Tool {name!r} requires Run Commands to be enabled in Settings",
        )

    required = _TOOL_REQUIRED[name]
    optional = _TOOL_OPTIONAL.get(name, {})
    args = call.get("args") or call.get("arguments")
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except json.JSONDecodeError:
            return _error(
                call_id, "InvalidArguments", "arguments must be a JSON object"
            )
    parsed = _validate_args(args, required=required, optional=optional)
    if isinstance(parsed, str):
        return _error(call_id, "InvalidArguments", parsed)

    try:
        value = _dispatch(name, parsed, cwd=cwd)
    except Exception as exc:  # noqa: BLE001 — tool boundary
        return _error(call_id, "ToolFailure", str(exc))
    return {"id": call_id, "ok": True, "value": value}


def run_tool_calls(
    calls: list[dict[str, Any]],
    *,
    cwd: str,
    write_files: bool = True,
    run_commands: bool = True,
) -> list[dict[str, Any]]:
    return [
        run_tool_call(
            call,
            cwd=cwd,
            write_files=write_files,
            run_commands=run_commands,
        )
        for call in calls
    ]


def _validate_args(
    args: object,
    *,
    required: Mapping[str, str],
    optional: Mapping[str, str],
) -> dict[str, str] | str:
    if not isinstance(args, dict):
        return f"Expected object with required keys {sorted(required)}"
    missing = [key for key in required if key not in args]
    if missing:
        return f"Missing required keys: {missing}"
    allowed = set(required) | set(optional)
    unknown = sorted(set(args) - allowed)
    if unknown:
        return f"Unknown keys: {unknown}"
    if not all(isinstance(value, str) for value in args.values()):
        return "All argument values must be strings"
    return {str(key): str(value) for key, value in args.items()}


def _tool_description(name: str) -> str:
    return {
        "echo": "Echo text back unchanged.",
        "read_file": (
            "Read a UTF-8 text file under cwd (follows symlinks, including "
            "targets outside cwd). Optional offset/limit "
            "(1-based line numbers) return a window with metadata."
        ),
        "list_dir": (
            "List directory entries under cwd (follows symlinks, including "
            "targets outside cwd)."
        ),
        "search": (
            "Search file contents under cwd using ripgrep or grep "
            "(follows symlinks, including targets outside cwd)."
        ),
        "write_file": (
            "Create or overwrite a UTF-8 text file under cwd. "
            "Prefer str_replace for edits to existing files."
        ),
        "mkdir": "Create a directory under cwd (idempotent).",
        "str_replace": (
            "Replace text in an existing file under cwd. "
            "Requires a unique old_string match unless replace_all is true."
        ),
        "run_command": (
            "Run an allowlisted verification command under cwd. "
            "Pass argv as a JSON array string, e.g. "
            "'[\"pytest\",\"-q\"]'."
        ),
    }.get(name, name)


def _arg_description(tool: str, key: str) -> str:
    return {
        ("read_file", "path"): "Path under cwd.",
        ("read_file", "offset"): "Optional 1-based start line.",
        ("read_file", "limit"): "Optional max number of lines to return.",
        ("str_replace", "path"): "Existing file path under cwd.",
        ("str_replace", "old_string"): "Exact text to find.",
        ("str_replace", "new_string"): "Replacement text.",
        ("str_replace", "replace_all"): (
            'Optional "true" or "false" (default false).'
        ),
        ("run_command", "argv"): (
            'JSON array of argv strings, e.g. \'["pytest","-q"]\'.'
        ),
        ("write_file", "path"): "Path under cwd.",
        ("write_file", "content"): "Full UTF-8 file contents.",
        ("search", "path"): "Search root under cwd.",
        ("search", "query"): "Search pattern.",
        ("list_dir", "path"): "Directory under cwd.",
        ("mkdir", "path"): "Directory to create under cwd.",
        ("echo", "text"): "Text to echo.",
    }.get((tool, key), f"{tool} argument {key}")


def _dispatch(name: str, args: dict[str, str], *, cwd: str) -> Any:
    if name == "echo":
        return args["text"]
    if not cwd.strip():
        raise PermissionError("Disk tools require a non-empty cwd")
    if name == "read_file":
        return _read_file(cwd=cwd, args=args)
    if name == "list_dir":
        path = resolve_for_read(cwd, args["path"])
        return sorted(entry.name for entry in path.iterdir())
    if name == "search":
        return _search(cwd=cwd, path=args["path"], query=args["query"])
    if name == "write_file":
        content = args["content"]
        encoded = content.encode("utf-8")
        if len(encoded) > MAX_WRITE_BYTES:
            raise ValueError(
                f"Content exceeds max_write_bytes ({MAX_WRITE_BYTES}); "
                f"got {len(encoded)} bytes"
            )
        path = resolve_under_cwd(cwd, args["path"])
        path.parent.mkdir(parents=True, exist_ok=True)
        # Re-check containment after creating parents / before write.
        resolve_under_cwd(cwd, str(path))
        path.write_text(content, encoding="utf-8")
        return {"written": str(path), "bytes": len(encoded)}
    if name == "mkdir":
        path = resolve_under_cwd(cwd, args["path"])
        path.mkdir(parents=True, exist_ok=True)
        return {"path": str(path)}
    if name == "str_replace":
        return _str_replace(cwd=cwd, args=args)
    if name == "run_command":
        return _run_command(cwd=cwd, argv_json=args["argv"])
    raise ValueError(f"Unhandled tool: {name}")


def _read_file(*, cwd: str, args: dict[str, str]) -> dict[str, Any]:
    # Follow symlinks for the open; target may lie outside cwd.
    path = resolve_for_read(cwd, args["path"])
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines(keepends=True)
    total_lines = len(lines)
    offset_raw = args.get("offset", "").strip()
    limit_raw = args.get("limit", "").strip()

    if not offset_raw and not limit_raw:
        encoded = text.encode("utf-8")
        if len(encoded) > MAX_READ_BYTES:
            raise ValueError(
                f"File exceeds max_read_bytes ({MAX_READ_BYTES}); "
                f"got {len(encoded)} bytes. Use offset/limit to read a window."
            )
        return {
            "path": str(path),
            "content": text,
            "start_line": 1 if total_lines else 0,
            "end_line": total_lines,
            "total_lines": total_lines,
            "truncated": False,
        }

    start = _parse_positive_int(offset_raw or "1", field="offset")
    if start < 1:
        raise ValueError("offset must be >= 1")
    if total_lines == 0:
        return {
            "path": str(path),
            "content": "",
            "start_line": 0,
            "end_line": 0,
            "total_lines": 0,
            "truncated": False,
        }
    if start > total_lines:
        raise ValueError(
            f"offset {start} is past end of file ({total_lines} lines)"
        )
    if limit_raw:
        limit = _parse_positive_int(limit_raw, field="limit")
        if limit < 1:
            raise ValueError("limit must be >= 1")
    else:
        limit = total_lines - start + 1

    slice_lines = lines[start - 1 : start - 1 + limit]
    content = "".join(slice_lines)
    truncated = False
    encoded = content.encode("utf-8")
    if len(encoded) > MAX_READ_BYTES:
        content = encoded[:MAX_READ_BYTES].decode("utf-8", errors="ignore")
        truncated = True
        # Recompute end_line from returned content lines.
        returned = content.splitlines(keepends=True)
        end_line = start + len(returned) - 1 if returned else start - 1
    else:
        end_line = start + len(slice_lines) - 1
        if start - 1 + limit < total_lines and limit_raw:
            # Caller asked for a window; not a truncation error.
            pass
        elif start - 1 + limit < total_lines and not limit_raw:
            truncated = False
    return {
        "path": str(path),
        "content": content,
        "start_line": start,
        "end_line": end_line,
        "total_lines": total_lines,
        "truncated": truncated,
    }


def _str_replace(*, cwd: str, args: dict[str, str]) -> dict[str, Any]:
    path = resolve_under_cwd(cwd, args["path"])
    if not path.is_file():
        raise FileNotFoundError(f"File does not exist: {path}")
    text = path.read_text(encoding="utf-8")
    old = args["old_string"]
    new = args["new_string"]
    if old == "":
        raise ValueError("old_string must not be empty")
    replace_all = _parse_bool_flag(args.get("replace_all", "false"), "replace_all")
    count = text.count(old)
    if count == 0:
        raise ValueError("old_string not found in file (0 occurrences)")
    if not replace_all and count != 1:
        raise ValueError(
            f"old_string matched {count} times; "
            "provide a unique snippet or set replace_all to true"
        )
    replacements = count if replace_all else 1
    updated = text.replace(old, new) if replace_all else text.replace(old, new, 1)
    encoded = updated.encode("utf-8")
    if len(encoded) > MAX_WRITE_BYTES:
        raise ValueError(
            f"Result exceeds max_write_bytes ({MAX_WRITE_BYTES}); "
            f"got {len(encoded)} bytes"
        )
    path.write_text(updated, encoding="utf-8")
    return {
        "path": str(path),
        "replacements": replacements,
        "bytes": len(encoded),
    }


def _run_command(*, cwd: str, argv_json: str) -> dict[str, Any]:
    try:
        parsed = json.loads(argv_json)
    except json.JSONDecodeError as exc:
        raise ValueError("argv must be a JSON array of strings") from exc
    if not isinstance(parsed, list) or not parsed:
        raise ValueError("argv must be a non-empty JSON array of strings")
    if not all(isinstance(item, str) and item for item in parsed):
        raise ValueError("argv entries must be non-empty strings")
    argv = [str(item) for item in parsed]
    _assert_command_allowlisted(argv)

    executable = argv[0]
    resolved = shutil.which(executable)
    if resolved is None:
        raise FileNotFoundError(f"Executable not found on PATH: {executable}")
    run_argv = [resolved, *argv[1:]]
    root = str(Path(cwd).expanduser().resolve(strict=False))
    try:
        completed = subprocess.run(
            run_argv,
            check=False,
            capture_output=True,
            text=True,
            cwd=root,
            timeout=COMMAND_TIMEOUT_SECONDS,
            shell=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise TimeoutError(
            f"Command exceeded timeout of {COMMAND_TIMEOUT_SECONDS}s: {argv}"
        ) from exc

    stdout, stdout_truncated = _truncate_output(completed.stdout or "")
    stderr, stderr_truncated = _truncate_output(completed.stderr or "")
    return {
        "argv": argv,
        "exit_code": completed.returncode,
        "stdout": stdout,
        "stderr": stderr,
        "truncated": stdout_truncated or stderr_truncated,
    }


def _assert_command_allowlisted(argv: list[str]) -> None:
    head = Path(argv[0]).name
    if head in _DIRECT_COMMANDS:
        return
    if head in {"python", "python3"}:
        if len(argv) < 3 or argv[1] != "-m":
            raise PermissionError(
                "python/python3 is only allowed as 'python -m <module> ...'"
            )
        if argv[2] not in _PYTHON_MODULES:
            raise PermissionError(
                f"python -m {argv[2]!r} is not allowlisted; "
                f"allowed modules: {sorted(_PYTHON_MODULES)}"
            )
        return
    if head in {"npm", "npx"}:
        if len(argv) < 2:
            raise PermissionError("npm/npx requires a subcommand")
        sub = argv[1]
        if sub == "test":
            return
        if sub == "run":
            if len(argv) < 3 or not _NPM_SCRIPT_RE.fullmatch(argv[2]):
                raise PermissionError(
                    "npm run requires a simple script name "
                    "(letters, digits, :, _, -)"
                )
            return
        if head == "npx" and sub == "exec":
            if len(argv) < 3 or not _NPM_SCRIPT_RE.fullmatch(argv[2]):
                raise PermissionError(
                    "npx exec requires a simple package/command name"
                )
            return
        raise PermissionError(
            "npm/npx only allows: npm test, npm run <script>, npx exec <name>"
        )
    raise PermissionError(
        f"Command {head!r} is not allowlisted for run_command"
    )


def _truncate_output(text: str) -> tuple[str, bool]:
    encoded = text.encode("utf-8")
    if len(encoded) <= MAX_COMMAND_OUTPUT_BYTES:
        return text, False
    clipped = encoded[:MAX_COMMAND_OUTPUT_BYTES].decode("utf-8", errors="ignore")
    return clipped, True


def _parse_positive_int(raw: str, *, field: str) -> int:
    if not raw.isdigit():
        raise ValueError(f"{field} must be a positive integer string")
    return int(raw)


def _parse_bool_flag(raw: str, field: str) -> bool:
    normalized = raw.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off", ""}:
        return False
    raise ValueError(f"{field} must be true or false")


def _search(*, cwd: str, path: str, query: str) -> dict[str, Any]:
    root = resolve_for_read(cwd, path or ".")
    if not root.exists():
        raise FileNotFoundError(f"Search root does not exist: {root}")
    backend = _select_search_backend()
    if backend == "rg":
        argv = [
            "rg",
            "--line-number",
            "--color",
            "never",
            "--glob",
            "!.git/**",
            query,
            str(root),
        ]
    else:
        argv = [
            "grep",
            "-R",
            "-n",
            "-I",
            "--exclude-dir=.git",
            query,
            str(root),
        ]
    completed = subprocess.run(
        argv,
        check=False,
        capture_output=True,
        text=True,
        cwd=str(Path(cwd).resolve(strict=False)),
    )
    # rg/grep exit 1 = no matches; treat as success with empty output.
    if completed.returncode not in (0, 1):
        detail = (completed.stderr or completed.stdout or "").strip()
        raise RuntimeError(
            f"Search via {backend} failed "
            f"(exit {completed.returncode}): {detail}"
        )
    output = completed.stdout or ""
    lines = output.splitlines()
    truncated = False
    if len(lines) > MAX_SEARCH_LINES:
        lines = lines[:MAX_SEARCH_LINES]
        truncated = True
    text = "\n".join(lines)
    if len(text.encode("utf-8")) > MAX_SEARCH_BYTES:
        encoded = text.encode("utf-8")[:MAX_SEARCH_BYTES]
        text = encoded.decode("utf-8", errors="ignore")
        truncated = True
    return {
        "backend": backend,
        "root": str(root),
        "matches": text,
        "truncated": truncated,
    }


def _select_search_backend() -> str:
    if shutil.which("rg"):
        return "rg"
    if shutil.which("grep"):
        return "grep"
    raise RuntimeError(
        "Neither ripgrep (rg) nor grep is installed. "
        "Install ripgrep or grep to use the search tool."
    )


def _error(call_id: object, code: str, message: str) -> dict[str, Any]:
    return {
        "id": call_id,
        "ok": False,
        "error": {"code": code, "message": message},
    }
