"""Load and persist working artifacts without submitting to a model."""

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
    """Persist the current edit; leave history and Last-sent unchanged.

    Older revisions do not overwrite a newer persisted revision for the same
    side. The returned artifact reflects what the store kept after the write.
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
        text = artifact
        saved_revision = 0 if revision is None else revision
    active = store if store is not None else get_artifact_store()
    return active.put(model_side, text, revision=saved_revision)


def load_working_artifact(
    side: ModelSide | str, *, store: ArtifactStore | None = None,
) -> WorkingArtifact:
    """Load the persisted working artifact for a side (empty text if unset)."""
    model_side = ModelSide.from_value(side)
    active = store if store is not None else get_artifact_store()
    return active.get_artifact(model_side) or WorkingArtifact(side=model_side, text="")
