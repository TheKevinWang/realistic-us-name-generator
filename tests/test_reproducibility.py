"""Seeded reproducibility tests and the frozen algorithm-version fixture.

The frozen fixture records exact seeded output for package version 0.4.0.
Intentional changes to PRNG, category order, CDF search side, random-number
consumption, source ordering, display casing, or serialization must update the
package version and CHANGELOG.md.
"""

from __future__ import annotations

import dataclasses
import json

from realistic_us_name_generator import generate_names

FROZEN_FIXTURE = [
    {
        "first_name": "Esther",
        "last_name": "Mendoza",
        "full_name": "Esther Mendoza",
        "race_ethnicity": "hispanic",
        "sex": "female",
        "reference_population": "U.S. Census 2020 frequently occurring name tables",
        "data_revision": "sha256:b4eea1b231882ce356bf9a896a46bef097388197e543c5be66f52cee3effca26",
    },
    {
        "first_name": "Daisy",
        "last_name": "Ruiz",
        "full_name": "Daisy Ruiz",
        "race_ethnicity": "hispanic",
        "sex": "female",
        "reference_population": "U.S. Census 2020 frequently occurring name tables",
        "data_revision": "sha256:b4eea1b231882ce356bf9a896a46bef097388197e543c5be66f52cee3effca26",
    },
    {
        "first_name": "Nancy",
        "last_name": "Zhang",
        "full_name": "Nancy Zhang",
        "race_ethnicity": "hispanic",
        "sex": "female",
        "reference_population": "U.S. Census 2020 frequently occurring name tables",
        "data_revision": "sha256:b4eea1b231882ce356bf9a896a46bef097388197e543c5be66f52cee3effca26",
    },
]


def _serialize(records):
    return json.dumps(
        [dataclasses.asdict(record) for record in records], sort_keys=True
    )


def test_same_seed_is_byte_identical() -> None:
    assert _serialize(generate_names(count=5, seed=2020)) == _serialize(
        generate_names(count=5, seed=2020)
    )


def test_different_seeds_differ() -> None:
    first = _serialize(generate_names(count=50, seed=1))
    second = _serialize(generate_names(count=50, seed=2))
    assert first != second


def test_seed_none_is_allowed() -> None:
    records = generate_names(count=3)
    assert len(records) == 3


def test_frozen_seed_2020_fixture() -> None:
    records = generate_names(
        count=3, race_ethnicity="hispanic", sex="female", seed=2020
    )
    assert _serialize(records) == json.dumps(FROZEN_FIXTURE, sort_keys=True)
