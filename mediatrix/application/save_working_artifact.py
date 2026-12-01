"""Working artifact save stub."""

from mediatrix.domain.model_side import ModelSide
from mediatrix.domain.working_artifact import WorkingArtifact


def save_working_artifact(side: ModelSide, artifact: WorkingArtifact) -> None:
    """Persist the edited working artifact for the selected side."""
    raise NotImplementedError
