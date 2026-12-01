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
    store: ArtifactStore | None = None,
) -> WorkingArtifact:
    """Persist the edited working artifact for the selected side.

    Does not initiate a model request or mutate conversation history.
    """
    model_side = ModelSide.from_value(side)
    if isinstance(artifact, WorkingArtifact):
        if artifact.side is not model_side:
            raise ValueError(
                f"artifact side {artifact.side.value!r} does not match "
                f"requested side {model_side.value!r}"
            )
        text = artifact.text
        result = artifact
    else:
        if not isinstance(artifact, str):
            raise ValueError("artifact must be a WorkingArtifact or string")
        text = artifact
        result = WorkingArtifact(side=model_side, text=text)
    active = store if store is not None else get_artifact_store()
    active.put(model_side, text)
    return result
