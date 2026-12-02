"""Shared defaults, validation, and store wiring for settings use cases."""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from typing import Any, Mapping

from mediatrix.domain.capability_flags import CapabilityFlags
from mediatrix.domain.coding_harness import CodingHarness
from mediatrix.domain.llm_provider import LlmProvider
from mediatrix.domain.model_role import (
    ModelRole,
    ResponseDisplayPreference,
    parse_generation_parameters,
    parse_response_display,
)
from mediatrix.domain.model_side import ModelSide
from mediatrix.infrastructure.settings_store import SettingsStore
from mediatrix.paths import data_dir

_DEFAULT_GENERATION_PARAMETERS: dict[str, float | int] = {
    "temperature": 0.7,
    "max_tokens": 4096,
    "top_p": 1.0,
}

_DEFAULT_BY_SIDE: dict[ModelSide, dict[str, Any]] = {
    ModelSide.A: {
        "role_label": "Architect / Critic",
        "description": "Does not have source access",
        "system_prompt": "",
        "provider": LlmProvider.OPENAI.value,
        "model": "",
        "cwd": "",
        "harness": CodingHarness.NONE.value,
        "write_files": False,
        "run_commands": False,
        "generation_parameters": dict(_DEFAULT_GENERATION_PARAMETERS),
        "capability_flags": {
            "has_source_code_access": False,
            "can_use_tools": False,
        },
        "response_display": ResponseDisplayPreference.FINAL_RESULT_ONLY.value,
    },
    ModelSide.B: {
        "role_label": "Developer",
        "description": "",
        "system_prompt": "",
        "provider": LlmProvider.OPENAI.value,
        "model": "",
        "cwd": "",
        "harness": CodingHarness.BUILT_IN.value,
        "write_files": True,
        "run_commands": True,
        "generation_parameters": dict(_DEFAULT_GENERATION_PARAMETERS),
        "capability_flags": {
            "has_source_code_access": False,
            "can_use_tools": True,
        },
        "response_display": ResponseDisplayPreference.FINAL_RESULT_ONLY.value,
    },
}

_store: SettingsStore | None = None


def configure_settings_store(store: SettingsStore | None) -> None:
    """Set or clear the process-wide settings store used by application functions."""
    global _store
    _store = store


def get_settings_store() -> SettingsStore:
    """Return the configured store, creating a default file-backed store if needed."""
    global _store
    if _store is None:
        # Same durable location as `mediatrix daemon run` / server.create_app.
        _store = SettingsStore(data_dir() / "settings.sqlite3")
    return _store


def default_settings_for_side(side: ModelSide) -> dict[str, Any]:
    """Return the default configuration for a model side."""
    model_side = ModelSide.from_value(side)
    return deepcopy(_DEFAULT_BY_SIDE[model_side])


def normalize_side_settings(settings: Mapping[str, Any]) -> dict[str, Any]:
    """Validate and normalize a full per-side settings payload."""
    if not isinstance(settings, Mapping):
        raise ValueError("settings must be a mapping")

    unknown = set(settings) - {
        "role_label",
        "label",
        "description",
        "system_prompt",
        "standing_prompt",
        "provider",
        "model",
        "cwd",
        "harness",
        "write_files",
        "run_commands",
        "generation_parameters",
        "capability_flags",
        "response_display",
    }
    if unknown:
        raise ValueError(
            "Unknown settings fields: " + ", ".join(sorted(unknown))
        )

    role = ModelRole.from_mapping(settings)
    if "model" not in settings:
        raise ValueError("model is required")
    model = settings["model"]
    if not isinstance(model, str):
        raise ValueError("model must be a string")

    raw_provider = settings.get("provider", LlmProvider.OPENAI.value)
    provider = LlmProvider.from_value(raw_provider)
    cwd = normalize_cwd(settings.get("cwd", ""))
    harness = CodingHarness.from_value(
        settings.get("harness", CodingHarness.NONE.value)
    )
    write_files = normalize_bool_setting(
        settings.get("write_files", False), field="write_files"
    )
    run_commands = normalize_bool_setting(
        settings.get("run_commands", False), field="run_commands"
    )
    if provider is LlmProvider.CURSOR:
        model = normalize_cursor_model(model)

    generation_parameters = parse_generation_parameters(
        settings.get("generation_parameters", {})
    )
    raw_flags = dict(settings.get("capability_flags") or {})
    # cwd gates disk; Built-In / Vendor / Cursor enable tool-capable sides.
    raw_flags["has_source_code_access"] = bool(cwd)
    raw_flags["can_use_tools"] = (
        harness.uses_tools
        or harness.uses_vendor_cli
        or provider.uses_vendor_cli
    )
    flags = CapabilityFlags.from_mapping(raw_flags)
    response_display = parse_response_display(
        settings.get(
            "response_display",
            ResponseDisplayPreference.FINAL_RESULT_ONLY.value,
        )
    )

    return {
        **role.to_mapping(),
        "provider": provider.value,
        "model": model,
        "cwd": cwd,
        "harness": harness.value,
        "write_files": write_files,
        "run_commands": run_commands,
        "generation_parameters": generation_parameters,
        "capability_flags": flags.to_mapping(),
        "response_display": response_display.value,
    }


def normalize_cwd(value: object) -> str:
    """Return a normalized absolute cwd, or empty when disk access is denied."""
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ValueError("cwd must be a string")
    text = value.strip()
    if not text:
        return ""
    path = Path(text).expanduser()
    if not path.is_absolute():
        path = Path.cwd() / path
    return str(path.resolve(strict=False))


def normalize_cursor_model(value: str) -> str:
    """Require Cursor provider model ``agent`` or ``agent:<cursor-model>``."""
    text = value.strip()
    if not text:
        return "agent"
    from mediatrix.infrastructure.vendor_cli import parse_vendor_model

    spec = parse_vendor_model(text)
    if spec.binary != "agent":
        raise ValueError(
            "Cursor provider requires model 'agent' or 'agent:<cursor-model>'"
        )
    return spec.display


def normalize_write_files(value: object) -> bool:
    """Return whether write_file/mkdir/str_replace harness tools are allowed."""
    return normalize_bool_setting(value, field="write_files")


def normalize_run_commands(value: object) -> bool:
    """Return whether allowlisted run_command is allowed."""
    return normalize_bool_setting(value, field="run_commands")


def normalize_bool_setting(value: object, *, field: str) -> bool:
    """Normalize a checkbox-style boolean settings field."""
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and value in {0, 1}:
        return bool(value)
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in {"1", "true", "yes", "on"}:
            return True
        if normalized in {"", "0", "false", "no", "off"}:
            return False
    raise ValueError(f"{field} must be a boolean")
