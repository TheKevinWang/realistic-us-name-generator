"""Offline Census validation for data cleanup and audits.

Requires the development dependencies NumPy and PyArrow. Runtime generation
loads and prepares the embedded tables exclusively in Rust.
"""

from __future__ import annotations

import functools
import hashlib
from dataclasses import dataclass, field
from importlib.resources import as_file, files
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from ._constants import (
    RACE_CATEGORY_TO_COLUMN,
    RACE_COLUMNS,
    RACE_ETHNICITY_CATEGORIES,
    SEX_CATEGORIES,
    SEX_COLUMNS,
)
from ._curation import CLEANED_FIRST_NAME_ARTIFACT, CLEANED_SURNAME_ARTIFACT
from .errors import DataIntegrityError, UnsupportedConstraintError

FIRST_NAME_ARTIFACT = CLEANED_FIRST_NAME_ARTIFACT
SURNAME_ARTIFACT = CLEANED_SURNAME_ARTIFACT
ALL_OTHER_NAMES = "ALL OTHER NAMES"

_SCHEMA_VERSION = b"1"
_DATA_REVISION_PREFIX = b"realistic-us-name-generator-data-v1\x00"

# Internal matrices are stored in the public category order
# (RACE_ETHNICITY_CATEGORIES). The source tables store race/Hispanic-origin
# columns in a different order, so this maps each public column position to its
# source column index.
_PUBLIC_COLUMN_INDICES = [
    RACE_CATEGORY_TO_COLUMN[category] for category in RACE_ETHNICITY_CATEGORIES
]
_CATEGORY_INDEX = {category: i for i, category in enumerate(RACE_ETHNICITY_CATEGORIES)}
_SEX_INDEX = {sex: i for i, sex in enumerate(SEX_CATEGORIES)}


def _field(name: str, data_type: pa.DataType, *, nullable: bool = False) -> pa.Field:
    return pa.field(name, data_type, nullable=nullable)


def _schema(table_name: str, fields: list[pa.Field]) -> pa.Schema:
    return pa.schema(
        fields,
        metadata={
            b"ethnicolr.schema_version": _SCHEMA_VERSION,
            b"ethnicolr.table": table_name.encode("utf-8"),
        },
    )


FIRST_NAME_SCHEMA = _schema(
    "census-first-name",
    [
        _field("name", pa.string()),
        _field("rank", pa.int64(), nullable=True),
        _field("count", pa.int64()),
        _field("prop100k", pa.float64()),
        _field("cum_prop100k", pa.float64()),
        *[_field(column, pa.float64()) for column in RACE_COLUMNS],
        _field("pctmale", pa.float64()),
        _field("pctfemale", pa.float64()),
    ],
)

SURNAME_SCHEMA = _schema(
    "census-surname",
    [
        _field("name", pa.string()),
        _field("rank", pa.int64()),
        _field("count", pa.int64()),
        _field("prop100k", pa.float64()),
        _field("cum_prop100k", pa.float64()),
        *[_field(column, pa.float64()) for column in RACE_COLUMNS],
    ],
)


@dataclass(frozen=True)
class PreparedFirstNames:
    """Sampleable first-name rows and their distributions."""

    names: np.ndarray
    counts: np.ndarray
    count_cdf: np.ndarray
    race_cdf: np.ndarray
    sex_cdf: np.ndarray
    race_shares: np.ndarray
    sex_shares: np.ndarray


@dataclass(frozen=True)
class PreparedSurnames:
    """Sampleable surname rows and per-category distributions."""

    names: np.ndarray
    category_cdf: np.ndarray


@dataclass(frozen=True)
class PreparedTables:
    """All prepared sampling distributions for one packaged data revision."""

    first_names: PreparedFirstNames
    surnames: PreparedSurnames
    data_revision: str
    _conditional_cache: dict[tuple[str | None, str | None], np.ndarray] = field(
        default_factory=dict, repr=False, compare=False
    )

    def conditional_first_name_cdf(
        self, race_ethnicity: str | None, sex: str | None
    ) -> np.ndarray:
        """Return the cached immutable first-name CDF for a constraint pair."""
        key = (race_ethnicity, sex)
        cached = self._conditional_cache.get(key)
        if cached is not None:
            return cached
        cdf = _build_conditional_cdf(self.first_names, race_ethnicity, sex)
        self._conditional_cache[key] = cdf
        return cdf


def _make_immutable(array: np.ndarray) -> np.ndarray:
    array.flags.writeable = False
    return array


def _make_cdf(weights: np.ndarray, *, label: str) -> np.ndarray:
    total = float(weights.sum(dtype=np.float64))
    if not np.isfinite(total) or total <= 0:
        raise DataIntegrityError(f"{label}: nonpositive or non-finite total weight")
    cdf = np.cumsum(weights, dtype=np.float64) / total
    np.clip(cdf, 0.0, 1.0, out=cdf)
    cdf[-1] = 1.0
    return _make_immutable(cdf)


def _row_cdfs(shares: np.ndarray, *, label: str) -> np.ndarray:
    rows = np.empty((shares.shape[0], shares.shape[1]), dtype=np.float64)
    for i in range(shares.shape[0]):
        rows[i] = _make_cdf(shares[i], label=label)
    return _make_immutable(rows)


def _read_table(path: Path, expected_schema: pa.Schema, artifact: str) -> pa.Table:
    try:
        table = pq.read_table(path)
    except Exception as exc:  # pragma: no cover - depends on broken artifact
        raise DataIntegrityError(f"{artifact}: unreadable Parquet file") from exc
    if not table.schema.equals(expected_schema, check_metadata=True):
        raise DataIntegrityError(
            f"{artifact}: schema does not match the expected schema"
        )
    return table


def _read_bytes(path: Path, artifact: str) -> bytes:
    try:
        return path.read_bytes()
    except OSError as exc:
        raise DataIntegrityError(f"{artifact}: cannot read packaged bytes") from exc


def _names_array(column: pa.ChunkedArray, artifact: str) -> np.ndarray:
    raw = column.to_pylist()
    for i, value in enumerate(raw):
        if value is None or not isinstance(value, str):
            raise DataIntegrityError(
                f"{artifact}: row {i} has a null or non-string name"
            )
    normalized = [value.strip().upper() for value in raw]
    for i, value in enumerate(normalized):
        if not value:
            raise DataIntegrityError(f"{artifact}: row {i} has an empty name")
    if len(set(normalized)) != len(normalized):
        raise DataIntegrityError(f"{artifact}: duplicate names after normalization")
    return _make_immutable(np.asarray(normalized, dtype=object))


def _count_array(column: pa.ChunkedArray, artifact: str) -> np.ndarray:
    array = column.to_numpy(zero_copy_only=False).astype(np.float64, copy=True)
    if not np.all(np.isfinite(array)):
        raise DataIntegrityError(f"{artifact}: non-finite counts")
    if np.any(array < 0):
        raise DataIntegrityError(f"{artifact}: negative counts")
    return array


def _float_matrix(
    table: pa.Table, columns: tuple[str, ...], artifact: str
) -> np.ndarray:
    arrays = [
        table.column(column)
        .to_numpy(zero_copy_only=False)
        .astype(np.float64, copy=True)
        for column in columns
    ]
    matrix = np.stack(arrays, axis=1)
    if not np.all(np.isfinite(matrix)):
        raise DataIntegrityError(f"{artifact}: non-finite percentage values")
    if np.any(matrix < 0):
        raise DataIntegrityError(f"{artifact}: negative percentage values")
    return matrix


def _normalize_rows(shares: np.ndarray, artifact: str) -> np.ndarray:
    row_sums = shares.sum(axis=1, dtype=np.float64)
    if not np.all(np.isfinite(row_sums)) or np.any(row_sums <= 0):
        raise DataIntegrityError(f"{artifact}: a row has a nonpositive total share")
    return shares / row_sums[:, None]


def _prepare_first_names(path: Path) -> PreparedFirstNames:
    table = _read_table(path, FIRST_NAME_SCHEMA, FIRST_NAME_ARTIFACT)
    names = _names_array(table.column("name"), FIRST_NAME_ARTIFACT)
    counts = _count_array(table.column("count"), FIRST_NAME_ARTIFACT)
    source_race = _float_matrix(table, RACE_COLUMNS, FIRST_NAME_ARTIFACT)
    source_sex = _float_matrix(table, SEX_COLUMNS, FIRST_NAME_ARTIFACT)

    race = _normalize_rows(source_race[:, _PUBLIC_COLUMN_INDICES], FIRST_NAME_ARTIFACT)
    sex = _normalize_rows(source_sex, FIRST_NAME_ARTIFACT)

    aggregate_indices = np.flatnonzero(names == ALL_OTHER_NAMES)
    if aggregate_indices.size > 1:
        raise DataIntegrityError(
            f"{FIRST_NAME_ARTIFACT}: duplicate {ALL_OTHER_NAMES} rows"
        )
    keep = np.ones(names.size, dtype=bool)
    if aggregate_indices.size == 1:
        keep[aggregate_indices[0]] = False

    sample_names = names[keep]
    sample_counts = counts[keep]
    sample_race = race[keep]
    sample_sex = sex[keep]
    if sample_names.size == 0:
        raise DataIntegrityError(f"{FIRST_NAME_ARTIFACT}: no sampleable first names")

    for category, index in _CATEGORY_INDEX.items():
        if float((sample_counts * sample_race[:, index]).sum(dtype=np.float64)) <= 0:
            raise DataIntegrityError(
                f"{FIRST_NAME_ARTIFACT}: no positive support in category {category!r}"
            )
    for sex_label, index in _SEX_INDEX.items():
        if float((sample_counts * sample_sex[:, index]).sum(dtype=np.float64)) <= 0:
            raise DataIntegrityError(
                f"{FIRST_NAME_ARTIFACT}: no positive support in sex {sex_label!r}"
            )

    return PreparedFirstNames(
        names=_make_immutable(sample_names),
        counts=_make_immutable(sample_counts),
        count_cdf=_make_cdf(sample_counts, label=FIRST_NAME_ARTIFACT),
        race_cdf=_row_cdfs(sample_race, label=FIRST_NAME_ARTIFACT),
        sex_cdf=_row_cdfs(sample_sex, label=FIRST_NAME_ARTIFACT),
        race_shares=_make_immutable(sample_race),
        sex_shares=_make_immutable(sample_sex),
    )


def _prepare_surnames(path: Path) -> PreparedSurnames:
    table = _read_table(path, SURNAME_SCHEMA, SURNAME_ARTIFACT)
    names = _names_array(table.column("name"), SURNAME_ARTIFACT)
    if np.any(names == ALL_OTHER_NAMES):
        raise DataIntegrityError(
            f"{SURNAME_ARTIFACT}: unexpected {ALL_OTHER_NAMES} aggregate row"
        )
    counts = _count_array(table.column("count"), SURNAME_ARTIFACT)
    source_race = _float_matrix(table, RACE_COLUMNS, SURNAME_ARTIFACT)
    race = _normalize_rows(source_race[:, _PUBLIC_COLUMN_INDICES], SURNAME_ARTIFACT)

    cdfs = [
        _make_cdf(
            counts * race[:, index], label=f"{SURNAME_ARTIFACT} category {category}"
        )
        for index, category in enumerate(RACE_ETHNICITY_CATEGORIES)
    ]
    return PreparedSurnames(
        names=names, category_cdf=_make_immutable(np.stack(cdfs, axis=0))
    )


def _build_conditional_cdf(
    first_names: PreparedFirstNames, race_ethnicity: str | None, sex: str | None
) -> np.ndarray:
    if race_ethnicity is None and sex is None:
        return first_names.count_cdf
    weights = first_names.counts.copy()
    if race_ethnicity is not None:
        weights = weights * first_names.race_shares[:, _CATEGORY_INDEX[race_ethnicity]]
    if sex is not None:
        weights = weights * first_names.sex_shares[:, _SEX_INDEX[sex]]
    total = float(weights.sum(dtype=np.float64))
    if not np.isfinite(total) or total <= 0:
        raise UnsupportedConstraintError(
            "constraint "
            f"(race_ethnicity={race_ethnicity!r}, sex={sex!r}) "
            "has no supporting first names in the packaged tables"
        )
    label = f"conditional first names (race_ethnicity={race_ethnicity}, sex={sex})"
    return _make_cdf(weights, label=label)


def compute_data_revision(
    first_name_bytes: bytes,
    surname_bytes: bytes,
    *,
    first_name_schema_version: str = "1",
    surname_schema_version: str = "1",
) -> str:
    """Hash an unambiguous canonical byte sequence for both artifacts."""
    digest = hashlib.sha256()
    digest.update(_DATA_REVISION_PREFIX)
    for artifact, version, raw in (
        (FIRST_NAME_ARTIFACT, first_name_schema_version, first_name_bytes),
        (SURNAME_ARTIFACT, surname_schema_version, surname_bytes),
    ):
        digest.update(artifact.encode("utf-8"))
        digest.update(b"\x00")
        digest.update(version.encode("utf-8"))
        digest.update(b"\x00")
        digest.update(hashlib.sha256(raw).digest())
        digest.update(b"\x00")
    return "sha256:" + digest.hexdigest()


def _prepare_from_paths(first_name_path: Path, surname_path: Path) -> PreparedTables:
    first_name_bytes = _read_bytes(first_name_path, FIRST_NAME_ARTIFACT)
    surname_bytes = _read_bytes(surname_path, SURNAME_ARTIFACT)
    revision = compute_data_revision(first_name_bytes, surname_bytes)
    first_names = _prepare_first_names(first_name_path)
    surnames = _prepare_surnames(surname_path)
    return PreparedTables(
        first_names=first_names,
        surnames=surnames,
        data_revision=revision,
    )


@functools.lru_cache(maxsize=1)
def get_prepared_tables() -> PreparedTables:
    """Load and prepare the cleaned Census tables, cached for the process."""
    with (
        as_file(
            files("realistic_us_name_generator.data.census").joinpath(
                FIRST_NAME_ARTIFACT
            )
        ) as first_path,
        as_file(
            files("realistic_us_name_generator.data.census").joinpath(SURNAME_ARTIFACT)
        ) as surname_path,
    ):
        return _prepare_from_paths(first_path, surname_path)


def clear_prepared_tables_cache() -> None:
    """Drop the process-wide successful preparation cache (test helper)."""
    get_prepared_tables.cache_clear()
