"""Public Python adapter for the shared Rust name generator."""

from __future__ import annotations

import struct

from ._constants import RACE_ETHNICITY_CATEGORIES, SEX_CATEGORIES
from .models import GeneratedName

_CATEGORY_INDEX = {category: i for i, category in enumerate(RACE_ETHNICITY_CATEGORIES)}
_SEX_INDEX = {sex: i for i, sex in enumerate(SEX_CATEGORIES)}
_MAX_COUNT = 2 ** (8 * struct.calcsize("P")) - 1
_MAX_SEED = 2**128


def generate_names(
    count: int = 1,
    *,
    race_ethnicity: str | None = None,
    sex: str | None = None,
    seed: int | None = None,
) -> list[GeneratedName]:
    """Sample `count` attested US first-and-last name combinations.

    The race/Hispanic-origin and sex labels are sampling strata derived from
    the 2020 Census name tables; they are not claims about a real person. A
    generated full name can coincidentally match a real person. Passing an
    integer `seed` makes a call repeatable for the same package version and
    data revision; `seed=None` offers no replay guarantee.
    """
    if isinstance(count, bool) or not isinstance(count, int):
        raise ValueError("count must be an integer")
    if count <= 0:
        raise ValueError("count must be greater than zero")
    if count > _MAX_COUNT:
        raise ValueError(f"count must be at most {_MAX_COUNT} on this platform")
    if race_ethnicity is not None and (
        not isinstance(race_ethnicity, str) or race_ethnicity not in _CATEGORY_INDEX
    ):
        raise ValueError(
            f"race_ethnicity must be one of {', '.join(RACE_ETHNICITY_CATEGORIES)}; got {race_ethnicity!r}"
        )
    if sex is not None and (not isinstance(sex, str) or sex not in _SEX_INDEX):
        raise ValueError(f"sex must be one of {', '.join(SEX_CATEGORIES)}; got {sex!r}")
    if seed is not None:
        if isinstance(seed, bool) or not isinstance(seed, int):
            raise ValueError("seed must be an integer or None")
        if not 0 <= seed < _MAX_SEED:
            raise ValueError("seed must satisfy 0 <= seed < 2**128")

    # Offline data tools import this package before the extension can be built.
    from . import _native

    return [
        GeneratedName(*fields)
        for fields in _native.generate_names(
            count, race_ethnicity=race_ethnicity, sex=sex, seed=seed
        )
    ]
