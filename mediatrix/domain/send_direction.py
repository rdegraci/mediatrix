"""Send to A is Right-to-A; Send to B is Left-to-B."""

from __future__ import annotations

from enum import Enum

from mediatrix.domain.model_side import ModelSide


class SendDirection(str, Enum):
    """Define explicit transfer direction and which side owns the reply."""

    TO_A = "to_a"
    TO_B = "to_b"

    @classmethod
    def from_value(cls, value: object) -> SendDirection:
        """Parse a send direction from a string or enum value."""
        if isinstance(value, SendDirection):
            return value
        if isinstance(value, str):
            normalized = value.strip().lower().replace(" ", "_")
            aliases = {
                "a": cls.TO_A,
                "send_to_a": cls.TO_A,
                "to_a": cls.TO_A,
                "b": cls.TO_B,
                "send_to_b": cls.TO_B,
                "to_b": cls.TO_B,
            }
            if normalized in aliases:
                return aliases[normalized]
            raise ValueError(
                f"Invalid send direction {value!r}; expected 'to_a' or 'to_b'"
            )
        raise ValueError(
            f"Invalid send direction {value!r}; expected 'to_a' or 'to_b'"
        )

    @property
    def target(self) -> ModelSide:
        """Side that receives the request and owns the reply/history update."""
        if self is SendDirection.TO_A:
            return ModelSide.A
        return ModelSide.B

    @property
    def source(self) -> ModelSide:
        """Opposite panel that supplies the editable source artifact."""
        if self is SendDirection.TO_A:
            return ModelSide.B
        return ModelSide.A
