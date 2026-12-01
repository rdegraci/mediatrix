"""Explicit send to model A stub."""

from mediatrix.domain.compose_mode import ComposeMode
from mediatrix.domain.mediation_message import MediationMessage
from mediatrix.domain.working_artifact import WorkingArtifact


async def send_to_a(
    source: WorkingArtifact, message: MediationMessage, mode: ComposeMode
) -> WorkingArtifact:
    """Send B's edited artifact and the one-off instructions to model A."""
    raise NotImplementedError
