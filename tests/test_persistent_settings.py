"""Focused tests for Persistent A/B Settings."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from mediatrix.application._settings_support import (
    configure_settings_store,
    default_settings_for_side,
    normalize_side_settings,
)
from mediatrix.application.load_settings import load_settings
from mediatrix.application.reset_settings import reset_settings
from mediatrix.application.save_settings import save_settings
from mediatrix.domain.capability_flags import (
    CAN_USE_TOOLS_REMINDER,
    SOURCE_CODE_ACCESS_REMINDER,
    CapabilityFlags,
)
from mediatrix.domain.model_role import ModelRole, ResponseDisplayPreference
from mediatrix.domain.model_side import ModelSide
from mediatrix.infrastructure.settings_store import SettingsStore
from mediatrix.user_interface.settings_page import SettingsPage


@pytest.fixture
def store(tmp_path: Path) -> Iterator[SettingsStore]:
    path = tmp_path / "settings.sqlite3"
    settings_store = SettingsStore(path)
    configure_settings_store(settings_store)
    yield settings_store
    configure_settings_store(None)


def _full_settings(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "role_label": "Architect / Critic",
        "description": "Reviews designs",
        "system_prompt": "Stand as the architect.",
        "provider": "openai",
        "model": "gpt-test",
        "cwd": "",
        "harness": "none",
        "generation_parameters": {
            "temperature": 0.2,
            "max_tokens": 1024,
            "top_p": 0.9,
        },
        "capability_flags": {
            "has_source_code_access": False,
            "can_use_tools": False,
        },
        "response_display": ResponseDisplayPreference.FINAL_RESULT_ONLY.value,
    }
    payload.update(overrides)
    return payload


def test_defaults_are_final_result_only_for_both_sides(store: SettingsStore) -> None:
    for side in (ModelSide.A, ModelSide.B):
        loaded = load_settings(side, store=store)
        assert loaded["response_display"] == "final_result_only"
        assert loaded["provider"] == "openai"
        assert loaded["cwd"] == ""
        if side is ModelSide.A:
            assert loaded["harness"] == "none"
            assert loaded["capability_flags"] == {
                "has_source_code_access": False,
                "can_use_tools": False,
            }
        else:
            assert loaded["harness"] == "built_in"
            assert loaded["capability_flags"] == {
                "has_source_code_access": False,
                "can_use_tools": True,
            }


def test_cwd_gates_disk_access_flag(tmp_path: Path, store: SettingsStore) -> None:
    empty = normalize_side_settings(_full_settings(cwd=""))
    assert empty["cwd"] == ""
    assert empty["capability_flags"]["has_source_code_access"] is False

    project = tmp_path / "project"
    project.mkdir()
    with_cwd = normalize_side_settings(_full_settings(cwd=str(project)))
    assert with_cwd["cwd"] == str(project.resolve())
    assert with_cwd["capability_flags"]["has_source_code_access"] is True


def test_harness_gates_tool_flag() -> None:
    none = normalize_side_settings(_full_settings(harness="none"))
    assert none["harness"] == "none"
    assert none["capability_flags"]["can_use_tools"] is False

    built_in = normalize_side_settings(_full_settings(harness="built_in"))
    assert built_in["harness"] == "built_in"
    assert built_in["capability_flags"]["can_use_tools"] is True

    with pytest.raises(ValueError, match="harness"):
        normalize_side_settings(_full_settings(harness="external"))


def test_model_role_and_capability_validation() -> None:
    role = ModelRole(
        label="Developer",
        description="Implements",
        system_prompt="Write concrete code.",
    )
    assert role.to_mapping()["role_label"] == "Developer"

    with pytest.raises(ValueError, match="role label must not be empty"):
        ModelRole(label="  ", description="", system_prompt="")

    with pytest.raises(ValueError, match="has_source_code_access must be a boolean"):
        CapabilityFlags.from_mapping({"has_source_code_access": "yes"})

    with pytest.raises(ValueError, match="temperature"):
        normalize_side_settings(
            _full_settings(generation_parameters={"temperature": 9})
        )

    with pytest.raises(ValueError, match="response_display"):
        normalize_side_settings(_full_settings(response_display="tokens"))

    with pytest.raises(ValueError, match="Unknown settings fields"):
        normalize_side_settings(_full_settings(extra_field="nope"))

    with pytest.raises(ValueError, match="LLM provider"):
        normalize_side_settings(_full_settings(provider="acme"))


def test_capability_flags_provide_reminders_but_grant_none() -> None:
    flags = CapabilityFlags(has_source_code_access=True, can_use_tools=True)
    reminders = flags.reminder_texts()
    assert SOURCE_CODE_ACCESS_REMINDER in reminders
    assert CAN_USE_TOOLS_REMINDER in reminders
    assert all("grants no capabilities" in text for text in reminders)
    assert CapabilityFlags().reminder_texts() == ()


def test_persistence_of_all_fields_across_store_reopen(tmp_path: Path) -> None:
    db_path = tmp_path / "settings.sqlite3"
    first = SettingsStore(db_path)
    project = tmp_path / "repo"
    project.mkdir()
    custom_a = _full_settings(
        role_label="Generator",
        description="Drafts proposals",
        system_prompt="Be generative.",
        provider="xai",
        model="grok-test",
        cwd="",
        harness="built_in",
        generation_parameters={"temperature": 0.4, "max_tokens": 2048, "top_p": 0.8},
        capability_flags={
            "has_source_code_access": False,
            "can_use_tools": True,
        },
        response_display=ResponseDisplayPreference.LIVE_STREAM.value,
    )
    custom_b = _full_settings(
        role_label="Reviewer",
        description="Checks drafts",
        system_prompt="Be precise.",
        provider="anthropic",
        model="claude-test",
        cwd=str(project),
        harness="none",
        generation_parameters={"temperature": 0.1, "max_tokens": 512, "top_p": 1.0},
        capability_flags={
            "has_source_code_access": True,
            "can_use_tools": False,
        },
        response_display=ResponseDisplayPreference.FINAL_RESULT_ONLY.value,
    )
    save_settings(ModelSide.A, custom_a, store=first)
    save_settings(ModelSide.B, custom_b, store=first)
    first.close()

    reopened = SettingsStore(db_path)
    assert dict(load_settings(ModelSide.A, store=reopened)) == normalize_side_settings(
        custom_a
    )
    assert dict(load_settings(ModelSide.B, store=reopened)) == normalize_side_settings(
        custom_b
    )


def test_side_specific_reset_leaves_other_side_unchanged(
    tmp_path: Path, store: SettingsStore
) -> None:
    project = tmp_path / "side-b"
    project.mkdir()
    custom_a = _full_settings(role_label="Custom A", model="model-a")
    custom_b = _full_settings(
        role_label="Custom B",
        model="model-b",
        cwd=str(project),
        harness="built_in",
        response_display=ResponseDisplayPreference.LIVE_STREAM.value,
        capability_flags={
            "has_source_code_access": True,
            "can_use_tools": True,
        },
    )
    save_settings(ModelSide.A, custom_a, store=store)
    save_settings(ModelSide.B, custom_b, store=store)

    reset_settings(ModelSide.A, store=store)

    assert dict(load_settings(ModelSide.A, store=store)) == default_settings_for_side(
        ModelSide.A
    )
    assert dict(load_settings(ModelSide.B, store=store)) == normalize_side_settings(
        custom_b
    )

    reset_settings(ModelSide.B, store=store)
    assert dict(load_settings(ModelSide.B, store=store)) == default_settings_for_side(
        ModelSide.B
    )


def test_settings_page_renders_separate_ab_forms(store: SettingsStore) -> None:
    save_settings(
        ModelSide.A,
        _full_settings(role_label="Left Role", model="model-a"),
        store=store,
    )
    save_settings(
        ModelSide.B,
        _full_settings(role_label="Right Role", model="model-b"),
        store=store,
    )
    html = SettingsPage().render()

    assert 'data-settings-side="a"' in html
    assert 'data-settings-side="b"' in html
    assert 'id="a-role_label"' in html
    assert 'id="b-role_label"' in html
    assert 'name="system_prompt"' in html
    assert 'name="provider"' in html
    assert 'name="model"' in html
    assert ">OpenAI<" in html
    assert ">xAI<" in html
    assert ">Anthropic<" in html
    assert 'name="response_display"' in html
    assert 'name="cwd"' in html
    assert "Working directory (cwd)" in html
    assert "Leave empty to deny disk access" in html
    assert 'name="harness"' in html
    assert ">Built-In<" in html
    assert ">None<" in html
    assert "Save LLM A" in html
    assert "Reset LLM B to defaults" in html
    assert "Left Role" in html
    assert "Right Role" in html
