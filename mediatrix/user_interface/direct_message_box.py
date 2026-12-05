"""Per-side message compose box for direct self-send."""

from __future__ import annotations

from html import escape

from mediatrix.domain.model_side import ModelSide


class DirectMessageBox:
    """Small compose field + Send for messaging one side directly."""

    def __init__(self, side: ModelSide | str, *, model: str = "") -> None:
        self.side = ModelSide.from_value(side)
        self.model = model

    def render(self) -> str:
        side = self.side.value
        title = self.side.heading(self.model)
        return f"""
  <div class="direct-message mt-2" data-direct-message="{escape(side)}">
    <label class="form-label" for="message-{escape(side)}">Message to {escape(title)}</label>
    <textarea class="form-control direct-message-text" id="message-{escape(side)}"
              data-side="{escape(side)}" rows="3"
              placeholder="Message for {escape(title)}"></textarea>
    <div class="d-flex justify-content-end mt-2">
      <button type="button" class="btn btn-sm btn-primary" id="direct-send-{escape(side)}"
              data-side="{escape(side)}" data-send-path="/api/send/{escape(side)}">
        Send
      </button>
    </div>
  </div>
"""
