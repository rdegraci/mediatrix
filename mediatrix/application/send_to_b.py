"""Explicit send to model B stub."""

from mediatrix.domain.compose_mode import ComposeMode
from mediatrix.domain.mediation_message import MediationMessage
from mediatrix.domain.working_artifact import WorkingArtifact


async def send_to_b(
    source: WorkingArtifact, message: MediationMessage, mode: ComposeMode
) -> WorkingArtifact:
    """Send A's edited artifact and the one-off instructions to model B."""
    raise NotImplementedError
