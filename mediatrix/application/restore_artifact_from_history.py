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
    """Copy an explicitly selected message or range into that side's artifact.

    Validates the selection through the Domain. Persists into the same side's
    working artifact only. Does not send to a model and does not mutate history.
    """
    model_side = ModelSide.from_value(side)
    parsed = (
        selection
        if isinstance(selection, HistorySelection)
        else HistorySelection.from_mapping(selection)
    )
    active_history = history_store if history_store is not None else get_history_store()
    turns = active_history.list_turns(model_side)
    text = parsed.extract_text(turns, expected_side=model_side)
    artifact = WorkingArtifact(side=model_side, text=text)
    save_working_artifact(
        model_side,
        artifact,
        store=artifact_store if artifact_store is not None else get_artifact_store(),
    )
    return artifact
