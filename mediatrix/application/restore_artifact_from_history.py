"""Explicit artifact restoration stub."""

from mediatrix.domain.history_selection import HistorySelection
from mediatrix.domain.model_side import ModelSide
from mediatrix.domain.working_artifact import WorkingArtifact


def restore_artifact_from_history(
    side: ModelSide, selection: HistorySelection
) -> WorkingArtifact:
    """Copy an explicitly selected message or range into that side's artifact."""
    raise NotImplementedError
