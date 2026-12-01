"""Model settings retrieval stub."""

from collections.abc import Mapping

from mediatrix.domain.model_side import ModelSide


def load_settings(side: ModelSide) -> Mapping[str, object]:
    """Load persistent settings for the selected model side."""
    raise NotImplementedError
