"""Built-in coding harness tools, sandboxed to a side's cwd when set."""

from __future__ import annotations

import json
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

_TOOL_CONTRACTS: dict[str, dict[str, str]] = {
    "echo": {"text": "string"},
    "read_file": {"path": "string"},
    "list_dir": {"path": "string"},
    "search": {"path": "string", "query": "string"},
    "write_file": {"path": "string", "content": "string"},
    "mkdir": {"path": "string"},
}

_WRITE_TOOLS = frozenset({"write_file", "mkdir"})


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
    """Return True when Settings allow write_file/mkdir tools."""
    if not settings:
        return False
    return bool(settings.get("write_files"))


def tool_catalog(*, write_files: bool = True) -> dict[str, dict[str, str]]:
    """Return the built-in tool name → argument contract map."""
    return {
        name: contract.copy()
        for name, contract in _TOOL_CONTRACTS.items()
        if write_files or name not in _WRITE_TOOLS
    }


def openai_tool_schemas(*, write_files: bool = True) -> list[dict[str, Any]]:
    """OpenAI-compatible tools array for Chat Completions."""
    schemas: list[dict[str, Any]] = []
    for name, contract in tool_catalog(write_files=write_files).items():
        properties = {
            key: {"type": "string", "description": f"{name} argument {key}"}
            for key in contract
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
                        "required": list(contract.keys()),
                    },
                },
            }
        )
    return schemas


def harness_system_note(*, cwd: str, write_files: bool = True) -> str:
    """Standing note injected when Built-In harness is selected."""
    tools = ", ".join(sorted(tool_catalog(write_files=write_files)))
    if cwd.strip():
        disk = (
            f"Reads, writes, and searches are limited to cwd {cwd}."
            if write_files
            else f"Reads and searches are limited to cwd {cwd}; writes are disabled."
        )
        return (
            "Harness: Built-In coding harness is enabled. "
            f"Available tools: {tools}. "
            f"{disk}"
        )
    return (
        "Harness: Built-In coding harness is enabled, but cwd is empty so "
        "disk tools must not assume filesystem access. "
        f"Available tools: {tools}."
    )


def resolve_under_cwd(cwd: str, path: str) -> Path:
    """Resolve ``path`` under ``cwd``; reject escapes outside the sandbox."""
    root = Path(cwd).expanduser().resolve(strict=False)
    candidate = Path(path).expanduser()
    if not candidate.is_absolute():
        candidate = root / candidate
    resolved = candidate.resolve(strict=False)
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
) -> dict[str, Any]:
    """Execute one harness tool call, sandboxed when cwd is set."""
    call_id = call.get("id")
    name = call.get("tool") or call.get("name")
    if not isinstance(name, str) or name not in _TOOL_CONTRACTS:
        return _error(call_id, "UnknownTool", f"Unknown tool: {name!r}")
    if name in _WRITE_TOOLS and not write_files:
        return _error(
            call_id,
            "WriteFilesDisabled",
            f"Tool {name!r} requires Write Files to be enabled in Settings",
        )

    contract = _TOOL_CONTRACTS[name]
    args = call.get("args") or call.get("arguments")
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except json.JSONDecodeError:
            return _error(
                call_id, "InvalidArguments", "arguments must be a JSON object"
            )
    if (
        not isinstance(args, dict)
        or set(args.keys()) != set(contract.keys())
        or not all(isinstance(value, str) for value in args.values())
    ):
        return _error(call_id, "InvalidArguments", f"Expected {contract}")

    try:
        value = _dispatch(name, args, cwd=cwd)
    except Exception as exc:  # noqa: BLE001 — tool boundary
        return _error(call_id, "ToolFailure", str(exc))
    return {"id": call_id, "ok": True, "value": value}


def run_tool_calls(
    calls: list[dict[str, Any]],
    *,
    cwd: str,
    write_files: bool = True,
) -> list[dict[str, Any]]:
    return [
        run_tool_call(call, cwd=cwd, write_files=write_files) for call in calls
    ]


def _tool_description(name: str) -> str:
    return {
        "echo": "Echo text back unchanged.",
        "read_file": "Read a UTF-8 text file under cwd.",
        "list_dir": "List directory entries under cwd.",
        "search": "Search file contents under cwd using ripgrep or grep.",
        "write_file": "Create or overwrite a UTF-8 text file under cwd.",
        "mkdir": "Create a directory under cwd (idempotent).",
    }.get(name, name)


def _dispatch(name: str, args: dict[str, str], *, cwd: str) -> Any:
    if name == "echo":
        return args["text"]
    if not cwd.strip():
        raise PermissionError("Disk tools require a non-empty cwd")
    if name == "read_file":
        path = resolve_under_cwd(cwd, args["path"])
        data = path.read_bytes()
        if len(data) > MAX_READ_BYTES:
            raise ValueError(
                f"File exceeds max_read_bytes ({MAX_READ_BYTES}); "
                f"got {len(data)} bytes"
            )
        return data.decode("utf-8")
    if name == "list_dir":
        path = resolve_under_cwd(cwd, args["path"])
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
    raise ValueError(f"Unhandled tool: {name}")


def _search(*, cwd: str, path: str, query: str) -> dict[str, Any]:
    root = resolve_under_cwd(cwd, path or ".")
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
