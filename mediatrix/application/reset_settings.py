"""Restore and persist default configuration for one model side."""

from __future__ import annotations

from copy import deepcopy

from mediatrix.application._settings_support import (
    default_settings_for_side,
    get_settings_store,
)
from mediatrix.domain.model_side import ModelSide
from mediatrix.infrastructure.settings_store import SettingsStore


def reset_settings(
    side: ModelSide,
    *,
    store: SettingsStore | None = None,
) -> None:
    """Restore default settings for the selected model side."""
    model_side = ModelSide.from_value(side)
    active_store = store if store is not None else get_settings_store()
    active_store.put(model_side, deepcopy(default_settings_for_side(model_side)))
