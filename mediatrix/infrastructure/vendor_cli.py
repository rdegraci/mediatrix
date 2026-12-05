"""Vendor coding-CLI harness: agent / claude / codex via print mode."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from mediatrix.domain.coding_harness import CodingHarness

VENDOR_BINARIES = frozenset({"agent", "claude", "codex"})
VENDOR_TIMEOUT_SECONDS = 600

_SESSION_ID_RE = re.compile(
    r"(?i)\b(?:session[_\s-]?id|chat[_\s-]?id|conversation[_\s-]?id)\b"
    r"\s*[:=]\s*([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
    r"|[A-Za-z0-9_-]{8,})"
)


@dataclass(frozen=True)
class VendorCliSpec:
    """Parsed Model field for Harness=Vendor."""

    binary: str
    vendor_model: str | None = None

    @property
    def display(self) -> str:
        if self.vendor_model:
            return f"{self.binary}:{self.vendor_model}"
        return self.binary


@dataclass(frozen=True)
class VendorCliResult:
    """Outcome of one vendor CLI invocation."""

    text: str
    session_id: str | None
    argv: tuple[str, ...]
    exit_code: int
    stderr: str


Runner = Callable[..., subprocess.CompletedProcess[str]]


def vendor_harness_enabled(settings: Mapping[str, Any] | None) -> bool:
    """Return True when Settings select Vendor harness."""
    if not settings:
        return False
    try:
        return CodingHarness.from_value(
            settings.get("harness", "none")
        ).uses_vendor_cli
    except ValueError:
        return False


def require_cwd_for_vendor(settings: Mapping[str, Any]) -> str:
    """Return cwd for Vendor harness or raise if missing."""
    cwd = str(settings.get("cwd", "") or "").strip()
    if not cwd:
        raise RuntimeError(
            "Vendor harness requires a non-empty cwd. "
            "Set Working directory in Settings, or switch Harness to None."
        )
    return cwd


def parse_vendor_model(value: object) -> VendorCliSpec:
    """Parse Model as ``binary`` or ``binary:vendor_model``."""
    if not isinstance(value, str):
        raise ValueError("model must be a string for Vendor harness")
    text = value.strip()
    if not text:
        raise ValueError(
            "Vendor harness model must be a CLI name "
            f"({', '.join(sorted(VENDOR_BINARIES))}) "
            "or binary:model"
        )
    binary, sep, remainder = text.partition(":")
    binary = binary.strip().lower()
    vendor_model = remainder.strip() if sep else ""
    if binary not in VENDOR_BINARIES:
        raise ValueError(
            f"Unknown vendor CLI {binary!r}; expected one of "
            f"{sorted(VENDOR_BINARIES)}"
        )
    if sep and not vendor_model:
        raise ValueError("vendor model after ':' must not be empty")
    return VendorCliSpec(
        binary=binary,
        vendor_model=vendor_model or None,
    )


def vendor_system_note(*, cwd: str, spec: VendorCliSpec) -> str:
    """Standing note when Vendor harness is selected."""
    return (
        "Harness: Vendor coding CLI is enabled. "
        f"Send invokes {spec.display} in print mode under cwd {cwd}. "
        "Provider HTTP tools are not used; the CLI supplies its own tools. "
        "Write Files / Run Commands settings do not apply."
    )


def vendor_extra_dirs() -> tuple[Path, ...]:
    """Return common user install dirs (computed at call time for home)."""
    home = Path.home()
    return (
        home / ".local" / "bin",
        home / ".cursor" / "bin",
        Path("/usr/local/bin"),
        Path("/opt/homebrew/bin"),
    )


def resolve_vendor_binary(name: str) -> str | None:
    """Resolve a vendor CLI on PATH or common user install locations."""
    found = shutil.which(name)
    if found:
        return found
    for directory in vendor_extra_dirs():
        candidate = directory / name
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate.resolve())
    return None


def run_vendor_cli(
    *,
    spec: VendorCliSpec,
    cwd: str,
    prompt: str,
    session_id: str | None = None,
    runner: Runner | None = None,
    which: Callable[[str], str | None] | None = None,
    timeout: int = VENDOR_TIMEOUT_SECONDS,
) -> VendorCliResult:
    """Run one vendor CLI print-mode turn and return text plus session id."""
    if not prompt.strip():
        raise ValueError("vendor prompt must not be empty")
    root = str(Path(cwd).expanduser().resolve(strict=False))
    find = which or resolve_vendor_binary
    run = runner or subprocess.run
    resolved = find(spec.binary)
    if resolved is None:
        raise FileNotFoundError(
            f"Vendor CLI {spec.binary!r} not found on PATH "
            f"(also checked {', '.join(str(p) for p in vendor_extra_dirs())})"
        )

    if spec.binary == "agent":
        return _run_agent(
            resolved=resolved,
            spec=spec,
            cwd=root,
            prompt=prompt,
            session_id=session_id,
            runner=run,
            timeout=timeout,
        )
    if spec.binary == "claude":
        return _run_claude(
            resolved=resolved,
            spec=spec,
            cwd=root,
            prompt=prompt,
            session_id=session_id,
            runner=run,
            timeout=timeout,
        )
    if spec.binary == "codex":
        return _run_codex(
            resolved=resolved,
            spec=spec,
            cwd=root,
            prompt=prompt,
            session_id=session_id,
            runner=run,
            timeout=timeout,
        )
    raise ValueError(f"Unhandled vendor CLI: {spec.binary}")


def _run_agent(
    *,
    resolved: str,
    spec: VendorCliSpec,
    cwd: str,
    prompt: str,
    session_id: str | None,
    runner: Runner,
    timeout: int,
) -> VendorCliResult:
    # This agent has no create-chat command. A new chat is a UUID
    # (--session-id); a later Send resumes that id.
    active_session = session_id or str(uuid.uuid4())
    argv = [
        resolved,
        "-p",
        "--output-format",
        "plain",
        "--cwd",
        cwd,
        "--always-approve",
    ]
    if spec.vendor_model:
        argv.extend(["--model", spec.vendor_model])
    if session_id:
        argv.extend(["--resume", active_session])
    else:
        argv.extend(["--session-id", active_session])
    # A panel can exceed ARG_MAX or start with "-". The CLI reads it from a file.
    prompt_file = tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        prefix="mediatrix-agent-",
        suffix=".txt",
        delete=False,
    )
    prompt_path = Path(prompt_file.name)
    try:
        with prompt_file:
            prompt_file.write(prompt)
        argv.extend(["--prompt-file", str(prompt_path)])
        completed = runner(
            argv,
            check=False,
            capture_output=True,
            text=True,
            cwd=cwd,
            timeout=timeout,
            shell=False,
        )
        text = (completed.stdout or "").strip()
        stderr = (completed.stderr or "").strip()
        _raise_on_nonzero_exit("agent", completed.returncode, text, stderr)
        return VendorCliResult(
            text=text,
            session_id=active_session,
            argv=tuple(argv),
            exit_code=completed.returncode,
            stderr=stderr,
        )
    finally:
        prompt_path.unlink(missing_ok=True)


def _run_claude(
    *,
    resolved: str,
    spec: VendorCliSpec,
    cwd: str,
    prompt: str,
    session_id: str | None,
    runner: Runner,
    timeout: int,
) -> VendorCliResult:
    use_json = session_id is None
    argv = [
        resolved,
        "-p",
        "--dangerously-skip-permissions",
        "--output-format",
        "json" if use_json else "text",
    ]
    if spec.vendor_model:
        argv.extend(["--model", spec.vendor_model])
    if session_id:
        argv.extend(["--resume", session_id])
    argv.append(prompt)
    completed = runner(
        argv,
        check=False,
        capture_output=True,
        text=True,
        cwd=cwd,
        timeout=timeout,
        shell=False,
    )
    stdout = completed.stdout or ""
    stderr = (completed.stderr or "").strip()
    _raise_on_nonzero_exit("claude", completed.returncode, stdout, stderr)
    text, new_session = _extract_claude_result(stdout, prefer_json=use_json)
    return VendorCliResult(
        text=text,
        session_id=new_session or session_id,
        argv=tuple(argv),
        exit_code=completed.returncode,
        stderr=stderr,
    )


def _run_codex(
    *,
    resolved: str,
    spec: VendorCliSpec,
    cwd: str,
    prompt: str,
    session_id: str | None,
    runner: Runner,
    timeout: int,
) -> VendorCliResult:
    if session_id:
        argv = [
            resolved,
            "exec",
            "resume",
            session_id,
            "--dangerously-bypass-approvals-and-sandbox",
        ]
    else:
        argv = [
            resolved,
            "exec",
            "-C",
            cwd,
            "--dangerously-bypass-approvals-and-sandbox",
        ]
    if spec.vendor_model:
        argv.extend(["--model", spec.vendor_model])
    argv.append(prompt)
    completed = runner(
        argv,
        check=False,
        capture_output=True,
        text=True,
        cwd=cwd,
        timeout=timeout,
        shell=False,
    )
    stdout = completed.stdout or ""
    stderr = (completed.stderr or "").strip()
    _raise_on_nonzero_exit("codex", completed.returncode, stdout, stderr)
    text = stdout.strip()
    new_session = _extract_session_id(stdout) or _extract_session_id(stderr)
    return VendorCliResult(
        text=text,
        session_id=new_session or session_id,
        argv=tuple(argv),
        exit_code=completed.returncode,
        stderr=stderr,
    )


def _extract_claude_result(
    stdout: str, *, prefer_json: bool
) -> tuple[str, str | None]:
    text = stdout.strip()
    if prefer_json or text.startswith("{"):
        try:
            payload = json.loads(text)
        except json.JSONDecodeError:
            payload = None
        if isinstance(payload, Mapping):
            result = payload.get("result")
            if result is None:
                result = payload.get("text") or payload.get("content") or ""
            session = (
                payload.get("session_id")
                or payload.get("sessionId")
                or payload.get("conversation_id")
            )
            session_text = str(session).strip() if session else None
            return str(result).strip(), session_text or None
    return text, _extract_session_id(stdout)


def _raise_on_nonzero_exit(
    name: str, returncode: int, stdout: str, stderr: str
) -> None:
    """A non-zero exit is a failed Send even when the CLI printed text."""
    if returncode == 0:
        return
    detail = stderr.strip() or stdout.strip()
    raise RuntimeError(f"{name} failed (exit {returncode}): {detail}")


def _extract_session_id(text: str) -> str | None:
    match = _SESSION_ID_RE.search(text or "")
    if match:
        return match.group(1)
    return None


def build_vendor_prompt(
    *,
    standing_prompt: str,
    composed_user_text: str,
    history: Sequence[Mapping[str, str]] | None = None,
) -> str:
    """Build the prompt string sent to the vendor CLI."""
    parts: list[str] = []
    standing = standing_prompt.strip()
    if standing:
        parts.append(standing)
    if history:
        prior_bits: list[str] = []
        for turn in history:
            submission = str(turn.get("submission", "")).strip()
            reply = str(turn.get("reply", "")).strip()
            if submission:
                prior_bits.append(f"User:\n{submission}")
            if reply:
                prior_bits.append(f"Assistant:\n{reply}")
        if prior_bits:
            parts.append("Prior turns:\n" + "\n\n".join(prior_bits))
    parts.append(composed_user_text.strip())
    return "\n\n".join(part for part in parts if part)
