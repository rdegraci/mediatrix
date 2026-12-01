"""Explicit Send to B control: submits current Left panel text to POST /api/send/b."""

from __future__ import annotations

from typing import Any

from mediatrix.domain.compose_mode import ComposeMode
from mediatrix.domain.send_direction import SendDirection


class SendToBButton:
    """On click, capture A's current panel text, instruction, and compose mode."""

    path = "/api/send/b"
    direction = SendDirection.TO_B
    label = "Send to B"

    def build_request(
        self,
        *,
        source_text: str,
        instruction: str = "",
        compose_mode: ComposeMode | str = ComposeMode.APPEND,
    ) -> dict[str, Any]:
        """Build the API payload from the live opposite-panel text (may be unsaved)."""
        mode = ComposeMode.from_value(compose_mode)
        if not isinstance(source_text, str):
            raise ValueError("source_text must be a string")
        if not isinstance(instruction, str):
            raise ValueError("instruction must be a string")
        return {
            "source_text": source_text,
            "instruction": instruction,
            "compose_mode": mode.value,
            "direction": self.direction.value,
        }

    def render(self) -> str:
        """Render the explicit Send to B button markup."""
        return (
            f'<button type="button" class="btn btn-primary" id="send-to-b" '
            f'data-send-path="{self.path}" data-source-side="a" '
            f'data-target-side="b">{self.label}</button>'
        )
