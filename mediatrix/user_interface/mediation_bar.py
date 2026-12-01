"""Mediation controls: instruction textarea, compose mode, and Send buttons."""

from __future__ import annotations

from mediatrix.user_interface.prepend_append_toggle import PrependAppendToggle
from mediatrix.user_interface.send_to_a_button import SendToAButton
from mediatrix.user_interface.send_to_b_button import SendToBButton


class MediationBar:
    """Render the one-off instruction row with Prepend/Append and Send controls."""

    def __init__(
        self,
        *,
        toggle: PrependAppendToggle | None = None,
        send_a: SendToAButton | None = None,
        send_b: SendToBButton | None = None,
    ) -> None:
        self.toggle = toggle or PrependAppendToggle()
        self.send_a = send_a or SendToAButton()
        self.send_b = send_b or SendToBButton()

    def render(self) -> str:
        return f"""
<section class="mediation-bar border rounded p-3" data-row="mediation-controls">
  <label class="form-label" for="mediation-message">Instruction</label>
  <textarea class="form-control mb-3" id="mediation-message" rows="3"
            placeholder="One-off framing for the next Send"></textarea>
  <div class="d-flex flex-wrap align-items-center gap-3">
    {self.toggle.render()}
    <div class="ms-auto d-flex gap-2">
      {self.send_a.render()}
      {self.send_b.render()}
    </div>
  </div>
</section>
"""
