"""Load and persist the edited working artifact for one side without sending."""

from __future__ import annotations

from mediatrix.application._workspace_support import get_artifact_store
from mediatrix.domain.model_side import ModelSide
from mediatrix.domain.working_artifact import WorkingArtifact
from mediatrix.infrastructure.artifact_store import ArtifactStore


def load_working_artifact(
    side: ModelSide | str,
    *,
    store: ArtifactStore | None = None,
) -> WorkingArtifact:
    """Retrieve the current working artifact for the selected side."""
    model_side = ModelSide.from_value(side)
    active = store if store is not None else get_artifact_store()
    text = active.get(model_side) or ""
    return WorkingArtifact(side=model_side, text=text)


def save_working_artifact(
    side: ModelSide | str,
    artifact: WorkingArtifact | str,
    *,
    store: ArtifactStore | None = None,
) -> WorkingArtifact:
    """Persist the edited working artifact for the selected side."""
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
