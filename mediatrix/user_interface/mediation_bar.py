"""Mediation controls: instruction textarea, compose mode, and Send buttons."""

from __future__ import annotations

from html import escape

from mediatrix.domain.compose_mode import ComposeMode
from mediatrix.user_interface.prepend_append_toggle import PrependAppendToggle
from mediatrix.user_interface.send_to_a_button import SendToAButton
from mediatrix.user_interface.send_to_b_button import SendToBButton


class MediationBar:
    """Only an explicit Send button click submits to a model."""

    def __init__(self, *, toggle: PrependAppendToggle | None = None,
                 send_a: SendToAButton | None = None, send_b: SendToBButton | None = None,
                 instruction: str = "") -> None:
        self.toggle = toggle or PrependAppendToggle()
        self.send_a = send_a or SendToAButton()
        self.send_b = send_b or SendToBButton()
        self.set_instruction(instruction)

    @property
    def compose_mode(self) -> ComposeMode:
        return self.toggle.mode

    def set_compose_mode(self, mode: ComposeMode | str) -> ComposeMode:
        return self.toggle.set_mode(mode)

    def set_instruction(self, text: str) -> str:
        if not isinstance(text, str):
            raise ValueError("instruction must be a string")
        self.instruction = text
        return text

    def render(self) -> str:
        return f"""
<section class="mediation-bar border rounded p-3" data-row="mediation-controls">
  <label class="form-label" for="mediation-message">Instruction</label>
  <textarea class="form-control" id="mediation-message" rows="3"
            placeholder="One-off framing for the next Send">
{escape(self.instruction)}</textarea>
  <div class="form-text mb-3">
    Used only when you click <strong>Send to A</strong> or <strong>Send to B</strong>.
    Combined with the opposite panel via Prepend/Append. Leave empty to send the
    opposite panel alone. Enter in an LLM panel ignores this box (self-send).
  </div>
  <div class="d-flex flex-wrap align-items-center gap-3">
    {self.toggle.render()}
    <div class="ms-auto d-flex gap-2">
      {self.send_a.render()}
      {self.send_b.render()}
    </div>
  </div>
  <p id="workspace-error" role="status" class="text-danger mb-0"></p>
</section>
"""
