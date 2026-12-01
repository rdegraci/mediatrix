"""Persist submitted A/B settings for reuse across reloads and Sends."""

from __future__ import annotations

from collections.abc import Mapping

from mediatrix.application._settings_support import (
    get_settings_store,
    normalize_side_settings,
)
from mediatrix.domain.model_side import ModelSide
from mediatrix.infrastructure.settings_store import SettingsStore


def save_settings(
    side: ModelSide,
    settings: Mapping[str, object],
    *,
    store: SettingsStore | None = None,
) -> None:
    """Persist settings for the selected model side."""
    model_side = ModelSide.from_value(side)
    if not isinstance(settings, Mapping):
        raise ValueError("settings must be a mapping")
    normalized = normalize_side_settings(settings)
    active_store = store if store is not None else get_settings_store()
    active_store.put(model_side, normalized)
