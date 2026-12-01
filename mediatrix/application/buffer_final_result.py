"""Final response assembly stub."""

from collections.abc import AsyncIterable


async def buffer_final_result(text_chunks: AsyncIterable[str]) -> str:
    """Collect final-answer text chunks into a completed response."""
    raise NotImplementedError
