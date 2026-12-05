"""One Send through a vendor coding CLI (agent / claude / codex)."""

from __future__ import annotations

import json
import logging
from collections.abc import Mapping, Sequence
from typing import Any

from mediatrix.application.apply_capability_reminders import apply_capability_reminders
from mediatrix.domain.capability_flags import CapabilityFlags
from mediatrix.domain.conversation_turn import ConversationTurn
from mediatrix.domain.model_role import ModelRole
from mediatrix.domain.model_side import ModelSide
from mediatrix.infrastructure.session_store import SessionStore
from mediatrix.infrastructure.stream_buffer import StreamEvent
from mediatrix.infrastructure.vendor_cli import (
    build_vendor_prompt,
    parse_vendor_model,
    require_cwd_for_vendor,
    run_vendor_cli,
)

logger = logging.getLogger(__name__)


def run_vendor_turn(
    *,
    side: ModelSide,
    settings: Mapping[str, Any],
    history: Sequence[ConversationTurn],
    composed_user_text: str,
    session_store: SessionStore,
) -> tuple[str, list[StreamEvent]]:
    """Invoke the configured vendor CLI and return final text plus raw events."""
    cwd = require_cwd_for_vendor(dict(settings))
    spec = parse_vendor_model(settings.get("model", ""))
    role = ModelRole.from_mapping(settings)
    flags = CapabilityFlags.from_mapping(settings.get("capability_flags"))
    standing = apply_capability_reminders(
        role.standing_system_text(),
        flags,
        cwd=cwd,
        harness=str(settings.get("harness", "vendor")),
        write_files=bool(settings.get("write_files")),
        run_commands=bool(settings.get("run_commands")),
        model=str(settings.get("model", "") or ""),
    )
    prior = [
        {"submission": turn.submission, "reply": turn.reply}
        for turn in history
    ]
    # A resumed CLI chat already holds the briefing and earlier turns.
    # Sending them again makes every later call larger.
    session_id = session_store.get_vendor_session_id(side)
    prompt = build_vendor_prompt(
        standing_prompt="" if session_id else standing,
        composed_user_text=composed_user_text,
        history=() if session_id else prior,
    )
    events: list[StreamEvent] = [
        StreamEvent.tool(
            f"vendor:{spec.display}",
            raw=json.dumps(
                {
                    "binary": spec.binary,
                    "vendor_model": spec.vendor_model,
                    "cwd": cwd,
                    "resume": session_id,
                },
                sort_keys=True,
            ),
        )
    ]
    result = run_vendor_cli(
        spec=spec,
        cwd=cwd,
        prompt=prompt,
        session_id=session_id,
    )
    if result.exit_code != 0:
        detail = result.stderr.strip() or result.text.strip()
        raise RuntimeError(f"{spec.binary} failed (exit {result.exit_code}): {detail}")
    if result.session_id:
        session_store.set_vendor_session_id(side, result.session_id)
    if result.stderr:
        events.append(
            StreamEvent.tool(
                result.stderr,
                raw=json.dumps(
                    {"stderr": result.stderr, "exit_code": result.exit_code},
                    sort_keys=True,
                ),
            )
        )
    events.append(StreamEvent.answer(result.text))
    events.append(StreamEvent.done())
    logger.info(
        "Vendor turn completed binary=%s side=%s exit=%s",
        spec.binary,
        side.value,
        result.exit_code,
    )
    return result.text, events
