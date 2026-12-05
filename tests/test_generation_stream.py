"""Focused tests for generation status, final reply buffering, and raw stream."""

from __future__ import annotations

import pytest

from mediatrix.application.buffer_final_result import buffer_final_result
from mediatrix.application.toggle_raw_stream_view import toggle_raw_stream_view
from mediatrix.domain.generation_status import (
    GenerationPhase,
    GenerationStatus,
    get_generation_status,
    reset_generation_statuses,
)
from mediatrix.domain.model_role import ResponseDisplayPreference
from mediatrix.domain.model_side import ModelSide
from mediatrix.infrastructure.stream_buffer import (
    StreamBuffer,
    StreamBufferError,
    StreamEvent,
)
from mediatrix.user_interface.artifact_panel_a import ArtifactPanelA
from mediatrix.user_interface.artifact_panel_b import ArtifactPanelB
from mediatrix.user_interface.generating_indicator import GeneratingIndicator
from mediatrix.user_interface.raw_stream_view import RawStreamView


@pytest.fixture(autouse=True)
def _reset_statuses() -> None:
    reset_generation_statuses()
    yield
    reset_generation_statuses()


def test_split_answer_chunks_assemble_final_message() -> None:
    buffer = StreamBuffer()
    events = [
        StreamEvent.answer("Hel"),
        StreamEvent.answer("lo, "),
        StreamEvent.answer("world"),
        StreamEvent.done(),
    ]
    result = buffer_final_result(events, buffer=buffer)
    assert result == "Hello, world"
    assert buffer.final_message == "Hello, world"
    assert buffer.is_complete
    assert len(buffer.raw_events) == 4


def test_non_answer_events_stay_out_of_final_message() -> None:
    buffer = StreamBuffer()
    events = [
        StreamEvent.reasoning("thinking about the problem…"),
        StreamEvent.answer("Use "),
        StreamEvent.tool('{"name":"search","args":{}}'),
        StreamEvent.answer("a binary search."),
        StreamEvent.raw_event('data: {"keepalive":true}'),
        StreamEvent.done(),
    ]
    result = buffer_final_result(events, buffer=buffer)
    assert result == "Use a binary search."
    kinds = [event.kind.value for event in buffer.raw_events]
    assert kinds == ["reasoning", "answer", "tool", "answer", "raw", "done"]
    assert "thinking" not in result
    assert '{"name":"search"' not in result
    assert "keepalive" not in result


def test_independent_side_generation_state() -> None:
    status_a = get_generation_status(ModelSide.A)
    status_b = get_generation_status(ModelSide.B)
    status_a.start("prior A")
    status_b.start("prior B")

    buffer_final_result(
        [StreamEvent.answer("reply-A"), StreamEvent.done()],
        side=ModelSide.A,
    )
    assert status_a.phase is GenerationPhase.COMPLETED
    assert status_a.panel_text == "reply-A"
    assert status_b.phase is GenerationPhase.GENERATING
    assert status_b.panel_text == "prior B"

    with pytest.raises(StreamBufferError):
        buffer_final_result(
            [StreamEvent.answer("partial-B"), StreamEvent.error("boom")],
            side=ModelSide.B,
        )
    assert status_b.phase is GenerationPhase.FAILED
    assert status_b.panel_text == "prior B"
    assert status_a.panel_text == "reply-A"


def test_completion_replaces_prior_artifact() -> None:
    status = GenerationStatus(side=ModelSide.A)
    status.start("keep me until done")
    indicator = GeneratingIndicator(ModelSide.A, status=status)
    assert indicator.visible
    markup = indicator.render()
    assert "spinner-border" in markup
    assert "Generating…" in markup
    assert "d-none" not in markup
    assert status.panel_text == "keep me until done"

    final = buffer_final_result(
        [StreamEvent.answer("final reply"), StreamEvent.done()],
        status=status,
    )
    assert final == "final reply"
    assert status.phase is GenerationPhase.COMPLETED
    assert status.panel_text == "final reply"
    assert not indicator.visible
    assert "d-none" in indicator.render()


def test_failure_and_incomplete_do_not_replace_prior() -> None:
    status = GenerationStatus(side=ModelSide.B)
    status.start("stable prior")

    with pytest.raises(StreamBufferError, match="upstream"):
        buffer_final_result(
            [
                StreamEvent.answer("should not stick"),
                StreamEvent.error("upstream failed"),
            ],
            status=status,
        )
    assert status.phase is GenerationPhase.FAILED
    assert status.final_reply is None
    assert status.panel_text == "stable prior"

    status.start("stable prior again")
    with pytest.raises(StreamBufferError, match="before completion"):
        buffer_final_result(
            [StreamEvent.answer("truncated without done")],
            status=status,
        )
    assert status.phase is GenerationPhase.FAILED
    assert status.panel_text == "stable prior again"


def test_iterator_exception_clears_indicator_keeps_prior_artifact() -> None:
    """Raised mid-stream must fail the target, not leave it generating."""
    status = GenerationStatus(side=ModelSide.A)
    prior = "prior artifact intact"
    status.start(
        prior,
        response_display=ResponseDisplayPreference.LIVE_STREAM,
    )
    indicator = GeneratingIndicator(ModelSide.A, status=status)
    assert indicator.visible
    assert status.panel_text == prior

    def raising_stream():
        yield StreamEvent.answer("partial that must not stick")
        raise ConnectionError("transport disconnect")

    with pytest.raises(ConnectionError, match="transport disconnect"):
        buffer_final_result(raising_stream(), status=status)

    assert status.phase is GenerationPhase.FAILED
    assert status.error == "transport disconnect"
    assert status.final_reply is None
    assert status.answer_preview == ""
    assert status.panel_text == prior
    assert not status.is_generating
    assert not status.show_indicator
    assert not indicator.visible


def test_live_stream_override_previews_answer_only() -> None:
    status = GenerationStatus(side=ModelSide.A)
    status.start(
        "prior artifact",
        response_display=ResponseDisplayPreference.LIVE_STREAM,
    )
    buffer = StreamBuffer()
    buffer.ingest(StreamEvent.reasoning("hidden chain of thought"))
    buffer.ingest(StreamEvent.tool("tool chatter"))
    buffer.ingest(StreamEvent.answer("visible "))
    buffer.ingest(StreamEvent.answer("preview"))
    status.update_progress(
        answer_preview=buffer.answer_preview,
        raw_events=tuple(
            {"kind": e.kind.value, "text": e.text, "raw": e.raw}
            for e in buffer.raw_events
        ),
    )

    assert status.is_generating
    assert status.panel_text == "visible preview"
    assert "hidden" not in status.panel_text
    assert "tool" not in status.panel_text

    # Final-result-only keeps prior during generation even with answer preview.
    final_only = GenerationStatus(side=ModelSide.B)
    final_only.start(
        "prior B",
        response_display=ResponseDisplayPreference.FINAL_RESULT_ONLY,
    )
    final_only.update_progress(answer_preview="streaming text")
    assert final_only.panel_text == "prior B"


def test_toggle_raw_stream_view_does_not_edit_or_send() -> None:
    status = get_generation_status(ModelSide.A)
    status.start("artifact text")
    status.update_progress(
        answer_preview="preview",
        raw_events=(
            {"kind": "reasoning", "text": "think", "raw": "think"},
            {"kind": "answer", "text": "hi", "raw": "hi"},
        ),
    )
    view = RawStreamView(ModelSide.A, status=status)
    assert view.collapsed
    assert "open" not in view.render().split(">", 1)[0]

    returned = toggle_raw_stream_view(ModelSide.A, True)
    assert returned.raw_stream_visible is True
    assert not view.collapsed
    assert status.phase is GenerationPhase.GENERATING
    assert status.panel_text == "artifact text"
    assert status.final_reply is None
    html = view.render()
    assert " open>" in html or ' open"' in html or html.startswith(
        "<details"
    ) and " open" in html.split(">", 1)[0]
    assert "[reasoning] think" in html
    assert "[answer] hi" in html

    toggle_raw_stream_view(ModelSide.A, False)
    assert view.collapsed
    assert status.panel_text == "artifact text"


def test_panels_render_indicator_and_collapsed_raw_stream() -> None:
    status_a = get_generation_status(ModelSide.A)
    status_b = get_generation_status(ModelSide.B)
    status_a.start("left prior")
    status_b.start(
        "right prior",
        response_display=ResponseDisplayPreference.LIVE_STREAM,
    )
    status_b.update_progress(answer_preview="live B")

    panel_a = ArtifactPanelA(text=status_a.panel_text, status=status_a)
    panel_b = ArtifactPanelB(text=status_b.panel_text, status=status_b)
    html_a = panel_a.render()
    html_b = panel_b.render()
    stream_a = panel_a.render_stream()

    assert "spinner-border" in html_a
    assert "Generating…" in html_a
    assert "left prior" in html_a
    assert 'data-side="a"' in html_a
    # Spinner sits beside the title, not on a line below it.
    title_row_a = html_a.split("History</button>", 1)[0]
    assert "LLM A" in title_row_a
    assert "generating-indicator" in title_row_a
    assert "raw-stream-view" in stream_a
    assert "<details" in stream_a
    assert " open" not in stream_a.split("raw-stream-view", 1)[1].split(">", 1)[0]

    assert "spinner-border" in html_b
    assert "Generating…" in html_b
    assert "live B" in html_b
    assert "right prior" not in html_b
    title_row_b = html_b.split("History</button>", 1)[0]
    assert "LLM B" in title_row_b
    assert "generating-indicator" in title_row_b
