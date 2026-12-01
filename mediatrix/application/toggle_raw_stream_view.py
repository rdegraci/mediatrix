"""Raw stream visibility for the secondary inspector view."""

from __future__ import annotations

from mediatrix.domain.generation_status import GenerationStatus, get_generation_status
from mediatrix.domain.model_side import ModelSide


def toggle_raw_stream_view(
    side: ModelSide | str,
    visible: bool,
    *,
    status: GenerationStatus | None = None,
) -> GenerationStatus:
    """Set raw stream visibility for one side without editing or sending.

    Expanding or collapsing the raw stream view never modifies the working
    artifact and never initiates a model request.
    """
    target = status if status is not None else get_generation_status(side)
    target.set_raw_stream_visible(bool(visible))
    return target
