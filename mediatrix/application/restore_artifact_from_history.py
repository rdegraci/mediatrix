"""Explicit restore of selected history text into a working artifact."""

from __future__ import annotations

from mediatrix.application._send_support import get_artifact_store, get_history_store
from mediatrix.application.save_working_artifact import save_working_artifact
from mediatrix.domain.history_selection import HistorySelection
from mediatrix.domain.model_side import ModelSide
from mediatrix.domain.working_artifact import WorkingArtifact
from mediatrix.infrastructure.artifact_store import ArtifactStore
from mediatrix.infrastructure.history_store import HistoryStore


def restore_artifact_from_history(
    side: ModelSide | str,
    selection: HistorySelection | dict[str, object],
    *,
    history_store: HistoryStore | None = None,
    artifact_store: ArtifactStore | None = None,
) -> WorkingArtifact:
    """Restore a same-side message or range without sending or mutating history."""
    model_side = ModelSide.from_value(side)
    parsed = selection if isinstance(selection, HistorySelection) else HistorySelection.from_mapping(selection)
    active_history = history_store if history_store is not None else get_history_store()
    text = parsed.extract_text(active_history.list_turns(model_side), expected_side=model_side)
    active_artifacts = artifact_store if artifact_store is not None else get_artifact_store()
    prior = active_artifacts.get_artifact(model_side)
    return save_working_artifact(
        model_side, text, store=active_artifacts,
        revision=prior.revision + 1 if prior is not None else 0,
    )
