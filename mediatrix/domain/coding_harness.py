"""Per-side coding harness selection for Settings."""

from __future__ import annotations

from enum import Enum


class CodingHarness(str, Enum):
    """Whether a side uses the app's built-in coding harness or a vendor CLI."""

    NONE = "none"
    BUILT_IN = "built_in"
    VENDOR = "vendor"

    @classmethod
    def from_value(cls, value: object) -> CodingHarness:
        """Parse a harness choice from a string or enum value."""
        if isinstance(value, CodingHarness):
            return value
        if isinstance(value, str):
            normalized = value.strip().lower().replace("-", "_").replace(" ", "_")
            aliases = {
                "builtin": cls.BUILT_IN,
                "built_in": cls.BUILT_IN,
                "none": cls.NONE,
                "vendor": cls.VENDOR,
                "cli": cls.VENDOR,
            }
            if normalized in aliases:
                return aliases[normalized]
            try:
                return cls(normalized)
            except ValueError as exc:
                raise ValueError(
                    "Invalid harness "
                    f"{value!r}; expected 'built_in', 'vendor', or 'none'"
                ) from exc
        raise ValueError(
            "Invalid harness "
            f"{value!r}; expected 'built_in', 'vendor', or 'none'"
        )

    @property
    def label(self) -> str:
        return {
            CodingHarness.NONE: "None",
            CodingHarness.BUILT_IN: "Built-In",
            CodingHarness.VENDOR: "Vendor",
        }[self]

    @property
    def uses_tools(self) -> bool:
        """Return True when the Built-In tool loop should run."""
        return self is CodingHarness.BUILT_IN

    @property
    def uses_vendor_cli(self) -> bool:
        """Return True when Send should invoke a vendor coding CLI."""
        return self is CodingHarness.VENDOR
