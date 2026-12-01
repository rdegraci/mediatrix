"""Compose the user-facing text for an explicit Send."""

from __future__ import annotations

from mediatrix.domain.compose_mode import ComposeMode
from mediatrix.domain.mediation_message import MediationMessage
from mediatrix.domain.working_artifact import WorkingArtifact


def compose_payload(
    source: WorkingArtifact | str,
    message: MediationMessage | str,
    mode: ComposeMode | str,
) -> str:
    """Delegate text composition to the Domain using ComposeMode."""
    source_text = source.text if isinstance(source, WorkingArtifact) else str(source)
    mediation = MediationMessage.from_value(message)
    return mediation.compose_with(source_text, mode)
