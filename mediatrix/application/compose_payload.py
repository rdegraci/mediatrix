"""Outgoing message composition stub."""

from mediatrix.domain.compose_mode import ComposeMode
from mediatrix.domain.mediation_message import MediationMessage
from mediatrix.domain.working_artifact import WorkingArtifact


def compose_payload(
    source: WorkingArtifact, message: MediationMessage, mode: ComposeMode
) -> str:
    """Combine the edited source artifact and the one-off instructions."""
    raise NotImplementedError
