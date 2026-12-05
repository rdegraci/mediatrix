"""Focused tests for Prepend/Append and standing request context."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from mediatrix.application.apply_capability_reminders import (
    NO_DISK_ACCESS_REMINDER,
    NO_HARNESS_REMINDER,
    apply_capability_reminders,
    disk_cwd_reminder,
)
from mediatrix.application.compose_payload import compose_payload, compose_user_text
from mediatrix.domain.capability_flags import (
    CAN_USE_TOOLS_REMINDER,
    SOURCE_CODE_ACCESS_REMINDER,
    CapabilityFlags,
)
from mediatrix.infrastructure.built_in_harness import harness_system_note
from mediatrix.infrastructure.vendor_cli import (
    parse_vendor_model,
    vendor_system_note,
)
from mediatrix.domain.compose_mode import ComposeMode
from mediatrix.domain.conversation_turn import ConversationTurn
from mediatrix.domain.mediation_message import MediationMessage
from mediatrix.domain.model_role import ModelRole
from mediatrix.domain.model_side import ModelSide
from mediatrix.domain.working_artifact import WorkingArtifact
from mediatrix.user_interface.mediation_bar import MediationBar
from mediatrix.user_interface.prepend_append_toggle import PrependAppendToggle
from mediatrix.user_interface.workspace_page import WorkspacePage


def _target_settings(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "role_label": "Developer",
        "description": "Implements carefully",
        "system_prompt": "Be precise.",
        "model": "model-b",
        "cwd": "",
        "harness": "none",
        "generation_parameters": {"temperature": 0.2, "max_tokens": 256},
        "capability_flags": {
            "has_source_code_access": False,
            "can_use_tools": False,
        },
        "response_display": "final_result_only",
    }
    payload.update(overrides)
    return payload


def test_prepend_orders_instruction_before_source() -> None:
    text = compose_user_text(
        WorkingArtifact(side=ModelSide.A, text="source artifact"),
        MediationMessage("one-off instruction"),
        ComposeMode.PREPEND,
    )
    assert text == "one-off instruction\n\nsource artifact"


def test_append_orders_instruction_after_source() -> None:
    text = compose_user_text(
        "source artifact",
        "one-off instruction",
        ComposeMode.APPEND,
    )
    assert text == "source artifact\n\none-off instruction"


def test_empty_instruction_returns_source_only() -> None:
    assert (
        compose_user_text("only source", "", ComposeMode.PREPEND) == "only source"
    )
    assert compose_user_text("only source", "", ComposeMode.APPEND) == "only source"


def test_empty_source_returns_instruction_only() -> None:
    assert (
        compose_user_text("", "only instruction", ComposeMode.PREPEND)
        == "only instruction"
    )
    assert (
        compose_user_text("", "only instruction", ComposeMode.APPEND)
        == "only instruction"
    )


def test_both_empty_yields_empty_string() -> None:
    assert compose_user_text("", "", ComposeMode.APPEND) == ""
    assert MediationMessage("").compose_with("", ComposeMode.PREPEND) == ""


def test_mediation_message_stores_compose_mode() -> None:
    message = MediationMessage("note", mode="prepend")
    assert message.mode is ComposeMode.PREPEND
    assert message.compose_with("panel") == "note\n\npanel"
    assert message.compose_with("panel", ComposeMode.APPEND) == "panel\n\nnote"


def test_compose_payload_uses_target_settings_only() -> None:
    other_side = _target_settings(
        role_label="Architect / Critic",
        description="Reviews designs",
        system_prompt="Critique thoroughly.",
        model="model-a",
        capability_flags={
            "has_source_code_access": True,
            "can_use_tools": True,
        },
    )
    target = _target_settings(
        role_label="Developer",
        description="Implements",
        system_prompt="Write concrete code.",
        model="model-b",
        capability_flags={
            "has_source_code_access": False,
            "can_use_tools": False,
        },
    )
    # other_side is intentionally unused in the call — target-only settings.
    assert other_side["model"] == "model-a"

    prepared = compose_payload(
        WorkingArtifact(side=ModelSide.A, text="left text"),
        "please implement",
        ComposeMode.APPEND,
        target_settings=target,
    )

    assert prepared.model == "model-b"
    assert prepared.parameters == {"temperature": 0.2, "max_tokens": 256}
    system = prepared.messages[0]
    assert system["role"] == "system"
    assert "Role: Developer" in system["content"]
    assert "Description: Implements" in system["content"]
    assert "Write concrete code." in system["content"]
    assert "Architect / Critic" not in system["content"]
    assert "Critique thoroughly." not in system["content"]
    assert NO_DISK_ACCESS_REMINDER in system["content"]
    assert NO_HARNESS_REMINDER in system["content"]
    assert prepared.messages[-1] == {
        "role": "user",
        "content": "left text\n\nplease implement",
    }


def test_compose_payload_includes_enabled_reminders_without_tools() -> None:
    # Hold cwd/harness constant; only enabled flags should add their own reminders.
    target = _target_settings(
        cwd="/tmp/mediatrix-project",
        harness="built_in",
        write_files=True,
        capability_flags={
            "has_source_code_access": True,
            "can_use_tools": True,
        },
    )
    prepared = compose_payload(
        "artifact",
        "go",
        ComposeMode.PREPEND,
        target_settings=target,
    )
    system = prepared.messages[0]["content"]
    assert disk_cwd_reminder("/tmp/mediatrix-project") in system
    assert (
        harness_system_note(
            cwd="/tmp/mediatrix-project",
            write_files=True,
            run_commands=False,
        )
        in system
    )
    assert SOURCE_CODE_ACCESS_REMINDER in system
    assert CAN_USE_TOOLS_REMINDER in system
    assert prepared.messages[-1]["content"] == "go\n\nartifact"


def test_compose_payload_each_flag_adds_only_its_own_reminder() -> None:
    """With cwd/harness fixed, each enabled flag adds only its standardized text."""
    fixed_cwd = ""
    fixed_harness = "none"
    base = _target_settings(cwd=fixed_cwd, harness=fixed_harness)

    neither = compose_payload(
        "artifact",
        "go",
        ComposeMode.APPEND,
        target_settings={
            **base,
            "capability_flags": {
                "has_source_code_access": False,
                "can_use_tools": False,
            },
        },
    )
    neither_system = neither.messages[0]["content"]
    assert NO_DISK_ACCESS_REMINDER in neither_system
    assert NO_HARNESS_REMINDER in neither_system
    assert SOURCE_CODE_ACCESS_REMINDER not in neither_system
    assert CAN_USE_TOOLS_REMINDER not in neither_system

    source_only = compose_payload(
        "artifact",
        "go",
        ComposeMode.APPEND,
        target_settings={
            **base,
            "capability_flags": {
                "has_source_code_access": True,
                "can_use_tools": False,
            },
        },
    )
    source_system = source_only.messages[0]["content"]
    assert SOURCE_CODE_ACCESS_REMINDER in source_system
    assert CAN_USE_TOOLS_REMINDER not in source_system
    assert NO_DISK_ACCESS_REMINDER in source_system
    assert NO_HARNESS_REMINDER in source_system

    tools_only = compose_payload(
        "artifact",
        "go",
        ComposeMode.APPEND,
        target_settings={
            **base,
            "capability_flags": {
                "has_source_code_access": False,
                "can_use_tools": True,
            },
        },
    )
    tools_system = tools_only.messages[0]["content"]
    assert CAN_USE_TOOLS_REMINDER in tools_system
    assert SOURCE_CODE_ACCESS_REMINDER not in tools_system
    assert NO_DISK_ACCESS_REMINDER in tools_system
    assert NO_HARNESS_REMINDER in tools_system


def test_compose_payload_omits_disabled_reminders() -> None:
    target = _target_settings(
        cwd="",
        harness="none",
        capability_flags={
            "has_source_code_access": False,
            "can_use_tools": False,
        },
    )
    prepared = compose_payload(
        "artifact",
        "",
        ComposeMode.APPEND,
        target_settings=target,
    )
    system = prepared.messages[0]["content"]
    assert NO_DISK_ACCESS_REMINDER in system
    assert NO_HARNESS_REMINDER in system
    assert SOURCE_CODE_ACCESS_REMINDER not in system
    assert CAN_USE_TOOLS_REMINDER not in system
    assert "may read files under cwd" not in system


def test_apply_capability_reminders_inclusion_and_omission() -> None:
    base = "Standing briefing."
    none = apply_capability_reminders(base, CapabilityFlags())
    assert NO_DISK_ACCESS_REMINDER in none
    assert NO_HARNESS_REMINDER in none
    assert SOURCE_CODE_ACCESS_REMINDER not in none
    assert CAN_USE_TOOLS_REMINDER not in none

    with_cwd = apply_capability_reminders(
        base,
        {"has_source_code_access": True, "can_use_tools": False},
        cwd="/repo",
        harness="none",
    )
    assert disk_cwd_reminder("/repo") in with_cwd
    assert NO_HARNESS_REMINDER in with_cwd
    assert SOURCE_CODE_ACCESS_REMINDER in with_cwd
    assert CAN_USE_TOOLS_REMINDER not in with_cwd

    both = apply_capability_reminders(
        base,
        CapabilityFlags(has_source_code_access=True, can_use_tools=True),
        cwd="/repo",
        harness="built_in",
        write_files=True,
        run_commands=True,
    )
    assert disk_cwd_reminder("/repo") in both
    assert (
        harness_system_note(cwd="/repo", write_files=True, run_commands=True)
        in both
    )
    assert SOURCE_CODE_ACCESS_REMINDER in both
    assert CAN_USE_TOOLS_REMINDER in both

    read_only = apply_capability_reminders(
        base,
        CapabilityFlags(has_source_code_access=True, can_use_tools=True),
        cwd="/repo",
        harness="built_in",
        write_files=False,
        run_commands=False,
    )
    assert (
        harness_system_note(cwd="/repo", write_files=False, run_commands=False)
        in read_only
    )
    assert "Write tools are disabled" in read_only
    assert "run_command is disabled" in read_only

    vendor = apply_capability_reminders(
        base,
        CapabilityFlags(has_source_code_access=True, can_use_tools=True),
        cwd="/repo",
        harness="vendor",
        model="agent:composer-2",
    )
    assert (
        vendor_system_note(
            cwd="/repo",
            spec=parse_vendor_model("agent:composer-2"),
        )
        in vendor
    )

    reminders_only = apply_capability_reminders(
        "   ",
        CapabilityFlags(has_source_code_access=False, can_use_tools=False),
        cwd="",
        harness="none",
    )
    assert NO_DISK_ACCESS_REMINDER in reminders_only
    assert NO_HARNESS_REMINDER in reminders_only
    assert SOURCE_CODE_ACCESS_REMINDER not in reminders_only
    assert CAN_USE_TOOLS_REMINDER not in reminders_only


def test_apply_capability_reminders_flags_independent_of_cwd_harness() -> None:
    """Flag reminders toggle independently when cwd and harness stay fixed."""
    cwd = "/fixed/repo"
    harness = "none"
    fixed_disk = disk_cwd_reminder(cwd)

    source_only = apply_capability_reminders(
        "brief",
        CapabilityFlags(has_source_code_access=True, can_use_tools=False),
        cwd=cwd,
        harness=harness,
    )
    assert fixed_disk in source_only
    assert NO_HARNESS_REMINDER in source_only
    assert SOURCE_CODE_ACCESS_REMINDER in source_only
    assert CAN_USE_TOOLS_REMINDER not in source_only

    tools_only = apply_capability_reminders(
        "brief",
        CapabilityFlags(has_source_code_access=False, can_use_tools=True),
        cwd=cwd,
        harness=harness,
    )
    assert fixed_disk in tools_only
    assert NO_HARNESS_REMINDER in tools_only
    assert CAN_USE_TOOLS_REMINDER in tools_only
    assert SOURCE_CODE_ACCESS_REMINDER not in tools_only


def test_standing_system_text_formats_role_description_prompt() -> None:
    role = ModelRole(
        label="Architect / Critic",
        description="Does not have source access",
        system_prompt="Stay brief.",
    )
    text = role.standing_system_text()
    assert text == (
        "Role: Architect / Critic\n\n"
        "Description: Does not have source access\n\n"
        "Stay brief."
    )
    bare = ModelRole(label="Developer", description="", system_prompt="")
    assert bare.standing_system_text() == "Role: Developer"


def test_compose_payload_includes_target_history_only() -> None:
    now = datetime.now(timezone.utc)
    history = [
        ConversationTurn(
            side=ModelSide.B,
            submission="prior user",
            reply="prior assistant",
            created_at=now,
        )
    ]
    prepared = compose_payload(
        "next source",
        "next instruction",
        ComposeMode.APPEND,
        target_settings=_target_settings(),
        history=history,
    )
    contents = [m["content"] for m in prepared.messages]
    assert "prior user" in contents
    assert "prior assistant" in contents
    assert contents[-1] == "next source\n\nnext instruction"


def test_compose_payload_does_not_submit_a_request() -> None:
    """Composition prepares a payload object; no model caller is invoked."""
    prepared = compose_payload(
        "src",
        "msg",
        ComposeMode.APPEND,
        target_settings=_target_settings(),
    )
    assert prepared.model == "model-b"
    assert isinstance(prepared.messages, tuple)


def test_prepend_append_toggle_changes_mode_without_send() -> None:
    toggle = PrependAppendToggle()
    assert toggle.mode is ComposeMode.APPEND
    assert toggle.set_mode("prepend") is ComposeMode.PREPEND
    html = toggle.render()
    assert 'id="compose-prepend"' in html
    assert 'value="prepend"' in html
    assert " checked" in html
    assert 'id="compose-append"' in html


def test_mediation_bar_controls_do_not_submit() -> None:
    bar = MediationBar()
    bar.set_instruction("frame the transfer")
    bar.set_compose_mode(ComposeMode.PREPEND)
    assert bar.instruction == "frame the transfer"
    assert bar.compose_mode is ComposeMode.PREPEND
    html = bar.render()
    assert 'id="mediation-message"' in html
    assert "frame the transfer" in html
    assert 'data-compose-toggle="true"' in html
    assert 'id="send-to-a"' in html
    assert 'id="send-to-b"' in html
    assert 'data-row="mediation-controls"' in html
    assert "self-send" not in html


def test_workspace_includes_mediation_bar() -> None:
    html = WorkspacePage().render()
    assert 'data-row="working-artifacts"' in html
    assert 'data-row="mediation-controls"' in html
    assert "Prepend" in html
    assert "Append" in html
    assert "Send to A" in html
    assert "Send to B" in html
    assert 'id="message-a"' in html
    assert 'id="message-b"' in html
    assert 'id="direct-send-a"' in html
    assert 'id="direct-send-b"' in html


def test_compose_mode_rejects_invalid_values() -> None:
    with pytest.raises(ValueError, match="prepend|append"):
        ComposeMode.from_value("sideways")
