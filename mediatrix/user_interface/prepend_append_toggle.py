"""Prepend/Append toggle for one-off mediation instructions."""

from __future__ import annotations

from mediatrix.domain.compose_mode import ComposeMode


class PrependAppendToggle:
    """Capture whether the practitioner wants instruction before or after source text.

    Changing the mode updates local control state only; it never submits a Send.
    """

    def __init__(self, mode: ComposeMode | str = ComposeMode.APPEND) -> None:
        self.mode = ComposeMode.from_value(mode)

    def set_mode(self, mode: ComposeMode | str) -> ComposeMode:
        """Update the selected compose mode without issuing a model request."""
        self.mode = ComposeMode.from_value(mode)
        return self.mode

    def render(self) -> str:
        """Render Bootstrap radio toggle for prepend vs append."""
        prepend_checked = " checked" if self.mode is ComposeMode.PREPEND else ""
        append_checked = " checked" if self.mode is ComposeMode.APPEND else ""
        return (
            '<div class="btn-group" role="group" aria-label="Compose mode" '
            'data-compose-toggle="true">\n'
            '  <input type="radio" class="btn-check" name="compose_mode" '
            f'id="compose-prepend" value="prepend" autocomplete="off"'
            f"{prepend_checked}>\n"
            '  <label class="btn btn-outline-secondary" for="compose-prepend">'
            "Prepend</label>\n"
            '  <input type="radio" class="btn-check" name="compose_mode" '
            f'id="compose-append" value="append" autocomplete="off"'
            f"{append_checked}>\n"
            '  <label class="btn btn-outline-secondary" for="compose-append">'
            "Append</label>\n"
            "</div>"
        )
