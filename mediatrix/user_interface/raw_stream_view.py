"""Secondary raw stream inspector, collapsed by default."""

from __future__ import annotations

from html import escape
from typing import Any

from mediatrix.application.toggle_raw_stream_view import toggle_raw_stream_view
from mediatrix.domain.generation_status import GenerationStatus, get_generation_status
from mediatrix.domain.model_side import ModelSide


class RawStreamView:
    """Inspect raw response events separately from the working panels.

    Collapsed by default. Opening or closing never edits an artifact and
    never issues a Send. Reasoning and tool chatter belong here, not in the
    editable working artifact.
    """

    def __init__(
        self,
        side: ModelSide | str,
        *,
        status: GenerationStatus | None = None,
    ) -> None:
        self.side = ModelSide.from_value(side)
        self._status = status

    @property
    def status(self) -> GenerationStatus:
        if self._status is not None:
            return self._status
        return get_generation_status(self.side)

    @property
    def collapsed(self) -> bool:
        return not self.status.raw_stream_visible

    def expand(self) -> None:
        """Show the raw stream without editing or sending."""
        toggle_raw_stream_view(self.side, True, status=self.status)

    def collapse(self) -> None:
        """Hide the raw stream without editing or sending."""
        toggle_raw_stream_view(self.side, False, status=self.status)

    def set_visible(self, visible: bool) -> None:
        toggle_raw_stream_view(self.side, visible, status=self.status)

    def render(self) -> str:
        """Render a details region for raw events (collapsed by default)."""
        side_key = escape(self.side.value)
        expanded = self.status.raw_stream_visible
        open_attr = " open" if expanded else ""
        events = self.status.raw_events
        if events:
            body = escape(_format_events(events))
        else:
            body = escape("No raw stream events.")
        return (
            f'<details class="raw-stream-view mt-2" data-side="{side_key}"'
            f"{open_attr}>\n"
            f"  <summary>Raw stream</summary>\n"
            f'  <pre class="raw-stream-events small bg-light border p-2 mt-2 mb-0"'
            f' data-side="{side_key}">{body}</pre>\n'
            f"</details>"
        )


def _format_events(events: tuple[dict[str, Any], ...]) -> str:
    lines: list[str] = []
    for event in events:
        kind = str(event.get("kind", "raw"))
        text = str(event.get("text", ""))
        raw = str(event.get("raw", text))
        display = raw if raw else text
        lines.append(f"[{kind}] {display}")
    return "\n".join(lines)
