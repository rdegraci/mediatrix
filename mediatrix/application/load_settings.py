"""Load persistent A/B settings for display and request preparation."""

from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy

from mediatrix.application._settings_support import (
    default_settings_for_side,
    get_settings_store,
    normalize_side_settings,
)
from mediatrix.domain.model_side import ModelSide
from mediatrix.infrastructure.settings_store import SettingsStore


def load_settings(
    side: ModelSide,
    *,
    store: SettingsStore | None = None,
) -> Mapping[str, object]:
    """Load persistent settings for the selected model side."""
    model_side = ModelSide.from_value(side)
    active_store = store if store is not None else get_settings_store()
    stored = active_store.get(model_side)
    if stored is None:
        return deepcopy(default_settings_for_side(model_side))
    return normalize_side_settings(stored)
