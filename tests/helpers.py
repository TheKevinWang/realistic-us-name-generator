"""Independent readers that derive expected probabilities from packaged tables.

These helpers intentionally do not import the production preparation objects;
they recompute the same mathematical formulas directly from the packaged
Parquet cells so tests remain sensitive to production ordering or weight bugs.
"""

from __future__ import annotations

from importlib.resources import as_file, files

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from realistic_us_name_generator._constants import (
    RACE_CATEGORY_TO_COLUMN,
    RACE_COLUMNS,
    RACE_ETHNICITY_CATEGORIES,
    SEX_CATEGORIES,
    SEX_COLUMNS,
)

FIRST_NAME_FILE = "census_2020_first_names_cleaned.parquet"
SURNAME_FILE = "census_2020_cleaned.parquet"
ALL_OTHER_NAMES = "ALL OTHER NAMES"

COMMON_FIRST_NAMES = [
    "MICHAEL",
    "JOHN",
    "JAMES",
    "DAVID",
    "ROBERT",
    "MARY",
    "PATRICIA",
    "JENNIFER",
    "LINDA",
    "ELIZABETH",
]

COMMON_SURNAMES = [
    "SMITH",
    "JOHNSON",
    "WILLIAMS",
    "BROWN",
    "JONES",
    "GARCIA",
    "MILLER",
    "DAVIS",
    "RODRIGUEZ",
    "MARTINEZ",
]


def _read_first_names_table() -> pa.Table:
    resource = files("realistic_us_name_generator.data.census").joinpath(
        FIRST_NAME_FILE
    )
    with as_file(resource) as path:
        return pq.read_table(path)


def _read_surnames_table() -> pa.Table:
    resource = files("realistic_us_name_generator.data.census").joinpath(SURNAME_FILE)
    with as_file(resource) as path:
        return pq.read_table(path)


def _normalized_names(column) -> np.ndarray:
    return np.asarray(
        [value.strip().upper() for value in column.to_pylist()], dtype=object
    )


def _race_shares(table) -> np.ndarray:
    source = np.stack(
        [
            table.column(column)
            .to_numpy(zero_copy_only=False)
            .astype(np.float64, copy=True)
            for column in RACE_COLUMNS
        ],
        axis=1,
    )
    public = source[
        :, [RACE_CATEGORY_TO_COLUMN[category] for category in RACE_ETHNICITY_CATEGORIES]
    ]
    return public / public.sum(axis=1, keepdims=True)


def _sex_shares(table) -> np.ndarray:
    matrix = np.stack(
        [
            table.column(column)
            .to_numpy(zero_copy_only=False)
            .astype(np.float64, copy=True)
            for column in SEX_COLUMNS
        ],
        axis=1,
    )
    return matrix / matrix.sum(axis=1, keepdims=True)


def load_first_names() -> tuple[np.ndarray, np.ndarray]:
    """Return (names, counts) for sampleable first names."""
    table = _read_first_names_table()
    names = _normalized_names(table.column("name"))
    counts = (
        table.column("count")
        .to_numpy(zero_copy_only=False)
        .astype(np.float64, copy=True)
    )
    keep = names != ALL_OTHER_NAMES
    return names[keep], counts[keep]


def load_surnames() -> tuple[np.ndarray, np.ndarray]:
    """Return (names, counts) for the surname table."""
    table = _read_surnames_table()
    names = _normalized_names(table.column("name"))
    counts = (
        table.column("count")
        .to_numpy(zero_copy_only=False)
        .astype(np.float64, copy=True)
    )
    return names, counts


def first_name_marginal() -> tuple[np.ndarray, np.ndarray]:
    """Return (names, p(f)) where p(f) is proportional to published count."""
    names, counts = load_first_names()
    return names, counts / counts.sum()


def category_target() -> dict[str, float]:
    """Return P(c) = sum_f N_f R_{f,c} / sum_f N_f for sampleable first names."""
    table = _read_first_names_table()
    names = _normalized_names(table.column("name"))
    counts = (
        table.column("count")
        .to_numpy(zero_copy_only=False)
        .astype(np.float64, copy=True)
    )
    keep = names != ALL_OTHER_NAMES
    counts = counts[keep]
    race = _race_shares(table)[keep]
    total = float(counts.sum(dtype=np.float64))
    return {
        category: float((counts * race[:, index]).sum(dtype=np.float64)) / total
        for index, category in enumerate(RACE_ETHNICITY_CATEGORIES)
    }


def sex_target() -> dict[str, float]:
    """Return P(s) = sum_f N_f S_{f,s} / sum_f N_f for sampleable first names."""
    table = _read_first_names_table()
    names = _normalized_names(table.column("name"))
    counts = (
        table.column("count")
        .to_numpy(zero_copy_only=False)
        .astype(np.float64, copy=True)
    )
    keep = names != ALL_OTHER_NAMES
    counts = counts[keep]
    sex = _sex_shares(table)[keep]
    total = float(counts.sum(dtype=np.float64))
    return {
        sex_label: float((counts * sex[:, index]).sum(dtype=np.float64)) / total
        for index, sex_label in enumerate(SEX_CATEGORIES)
    }


def conditional_first_name_probs(
    race_ethnicity: str | None = None, sex: str | None = None
) -> tuple[np.ndarray, np.ndarray]:
    """Return (names, conditional p(f)) under the documented weight formulas."""
    names, counts = load_first_names()
    weights = counts.copy()
    if race_ethnicity is not None:
        table = _read_first_names_table()
        race = _race_shares(table)
        race = race[_normalized_names(table.column("name")) != ALL_OTHER_NAMES]
        weights = weights * race[:, RACE_ETHNICITY_CATEGORIES.index(race_ethnicity)]
    if sex is not None:
        table = _read_first_names_table()
        sex_shares = _sex_shares(table)
        sex_shares = sex_shares[
            _normalized_names(table.column("name")) != ALL_OTHER_NAMES
        ]
        weights = weights * sex_shares[:, SEX_CATEGORIES.index(sex)]
    total = float(weights.sum(dtype=np.float64))
    return names, weights / total


def surname_category_probs(category: str) -> tuple[np.ndarray, np.ndarray]:
    """Return (names, p(l)) proportional to N_l R_{l,c} for one category."""
    table = _read_surnames_table()
    names = _normalized_names(table.column("name"))
    counts = (
        table.column("count")
        .to_numpy(zero_copy_only=False)
        .astype(np.float64, copy=True)
    )
    race = _race_shares(table)
    weights = counts * race[:, RACE_ETHNICITY_CATEGORIES.index(category)]
    total = float(weights.sum(dtype=np.float64))
    return names, weights / total
