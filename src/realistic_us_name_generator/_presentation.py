"""Deterministic display casing for normalized uppercase source names."""

from __future__ import annotations

_SEPARATORS = (" ", "-", "'")


def display_case(name: str) -> str:
    """Capitalize after spaces, hyphens, and apostrophes; lowercase other letters.

    Preserves separators and every other character exactly. Uppercasing the
    result must reproduce the original normalized source name.
    """
    out: list[str] = []
    at_boundary = True
    for char in name:
        if char in _SEPARATORS:
            at_boundary = True
            out.append(char)
        elif char.isalpha():
            out.append(char.upper() if at_boundary else char.lower())
            at_boundary = False
        else:
            out.append(char)
            at_boundary = False
    return "".join(out)
