"""Conversation history retrieval stub."""

from mediatrix.domain.conversation_turn import ConversationTurn
from mediatrix.domain.model_side import ModelSide


def load_history(side: ModelSide) -> list[ConversationTurn]:
    """Load the full conversation history for the selected side."""
    raise NotImplementedError
