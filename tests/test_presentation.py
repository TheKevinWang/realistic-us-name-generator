"""Deterministic display-casing tests."""

from __future__ import annotations

import pytest

from realistic_us_name_generator._presentation import display_case


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("MARY", "Mary"),
        ("O'NEAL", "O'Neal"),
        ("ANNA-MARIE", "Anna-Marie"),
        ("DE LA CRUZ", "De La Cruz"),
        ("MCDONALD", "Mcdonald"),
        ("MC", "Mc"),
        ("A-B C", "A-B C"),
    ],
)
def test_display_casing(source: str, expected: str) -> None:
    assert display_case(source) == expected


def test_round_trip_uppercase_reproduces_source() -> None:
    sources = [
        "MARY",
        "O'NEAL",
        "ANNA-MARIE",
        "DE LA CRUZ",
        "MCDONALD",
        "SMITH",
        "M. D'ANGELO",
    ]
    for source in sources:
        assert display_case(source).upper() == source


def test_preserves_separators_and_other_characters() -> None:
    assert display_case("A1 B-C") == "A1 B-C"
    assert display_case("X  Y") == "X  Y"
