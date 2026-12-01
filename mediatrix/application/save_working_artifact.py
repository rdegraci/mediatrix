"""Persist the edited working artifact for one side without sending."""

from __future__ import annotations

from mediatrix.application._send_support import get_artifact_store
from mediatrix.domain.model_side import ModelSide
from mediatrix.domain.working_artifact import WorkingArtifact
from mediatrix.infrastructure.artifact_store import ArtifactStore


def save_working_artifact(
    side: ModelSide | str,
    artifact: WorkingArtifact | str,
    *,
    revision: int | None = None,
    store: ArtifactStore | None = None,
) -> WorkingArtifact:
    """Persist the edited working artifact for the selected side.

    Does not call a model, append history, or record last-sent. Blank and
    multiline text round-trip exactly.
    """
    model_side = ModelSide.from_value(side)
    if isinstance(artifact, WorkingArtifact):
        if artifact.side is not model_side:
            raise ValueError(
                f"artifact side {artifact.side.value!r} does not match "
                f"requested side {model_side.value!r}"
            )
        text = artifact.text
        saved_revision = artifact.revision if revision is None else revision
    else:
        if not isinstance(artifact, str):
            raise ValueError("artifact must be a WorkingArtifact or string")
        text = artifact
        saved_revision = 0 if revision is None else revision

    if not isinstance(saved_revision, int) or isinstance(saved_revision, bool):
        raise ValueError("revision must be an int")
    if saved_revision < 0:
        raise ValueError("revision must be >= 0")

    active = store if store is not None else get_artifact_store()
    return active.put(model_side, text, revision=saved_revision)


def load_working_artifact(
    side: ModelSide | str,
    *,
    store: ArtifactStore | None = None,
) -> WorkingArtifact:
    """Load the persisted working artifact for a side (empty text if unset)."""
    model_side = ModelSide.from_value(side)
    active = store if store is not None else get_artifact_store()
    stored = active.get_artifact(model_side)
    if stored is None:
        return WorkingArtifact(side=model_side, text="", revision=0)
    return stored
