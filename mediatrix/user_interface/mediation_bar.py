"""Mediation controls: instruction textarea, compose mode, and Send buttons."""

from __future__ import annotations

from html import escape

from mediatrix.domain.compose_mode import ComposeMode
from mediatrix.user_interface.prepend_append_toggle import PrependAppendToggle
from mediatrix.user_interface.send_to_a_button import SendToAButton
from mediatrix.user_interface.send_to_b_button import SendToBButton


class MediationBar:
    """Render the one-off instruction row with Prepend/Append and Send controls.

    Editing the instruction or toggling compose mode does not submit a request;
    only an explicit Send button click issues POST /api/send/{side}.
    """

    def __init__(
        self,
        *,
        toggle: PrependAppendToggle | None = None,
        send_a: SendToAButton | None = None,
        send_b: SendToBButton | None = None,
        instruction: str = "",
    ) -> None:
        self.toggle = toggle or PrependAppendToggle()
        self.send_a = send_a or SendToAButton()
        self.send_b = send_b or SendToBButton()
        self.instruction = instruction

    @property
    def compose_mode(self) -> ComposeMode:
        return self.toggle.mode

    def set_compose_mode(self, mode: ComposeMode | str) -> ComposeMode:
        """Update Prepend/Append without submitting a request."""
        return self.toggle.set_mode(mode)

    def set_instruction(self, text: str) -> str:
        """Update the one-off instruction without submitting a request."""
        if not isinstance(text, str):
            raise ValueError("instruction must be a string")
        self.instruction = text
        return self.instruction

    def render(self) -> str:
        """Render mediation controls for the workspace middle row."""
        return f"""
<section class="mediation-bar border rounded p-3" data-row="mediation-controls">
  <label class="form-label" for="mediation-message">Instruction</label>
  <textarea class="form-control mb-3" id="mediation-message" rows="3"
            placeholder="One-off framing for the next Send">{escape(self.instruction)}</textarea>
  <div class="d-flex flex-wrap align-items-center gap-3">
    {self.toggle.render()}
    <div class="ms-auto d-flex gap-2">
      {self.send_a.render()}
      {self.send_b.render()}
    </div>
  </div>
</section>
"""
