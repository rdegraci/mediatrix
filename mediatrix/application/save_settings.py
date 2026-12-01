"""Model settings save stub."""

from collections.abc import Mapping

from mediatrix.domain.model_side import ModelSide


def save_settings(side: ModelSide, settings: Mapping[str, object]) -> None:
    """Persist settings for the selected model side."""
    raise NotImplementedError
