"""Public exceptions for the realistic US name generator."""

__all__ = ["DataIntegrityError", "UnsupportedConstraintError"]


class DataIntegrityError(RuntimeError):
    """Census data is invalid or unreadable."""


class UnsupportedConstraintError(ValueError):
    """The Census tables contain no first names supporting the constraints."""
