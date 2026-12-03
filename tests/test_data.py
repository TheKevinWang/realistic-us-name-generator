"""Milestone 2: strict loading, validation, prepared tables, and data revision."""

from __future__ import annotations

import hashlib
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from realistic_us_name_generator import DataIntegrityError
from realistic_us_name_generator._curation import (
    ORIGINAL_FIRST_NAME_ARTIFACT,
    ORIGINAL_SURNAME_ARTIFACT,
)
from realistic_us_name_generator._data import (
    FIRST_NAME_ARTIFACT,
    FIRST_NAME_SCHEMA,
    SURNAME_ARTIFACT,
    SURNAME_SCHEMA,
    _count_array,
    _names_array,
    _prepare_from_paths,
    clear_prepared_tables_cache,
    compute_data_revision,
    get_prepared_tables,
)

EXPECTED_REVISION = (
    "sha256:b4eea1b231882ce356bf9a896a46bef097388197e543c5be66f52cee3effca26"
)

FIRST_NAME_SHA256 = "855bd167a4268d8a086920dbae2312d3c7bf6ef56515825621cdcfb38d5d51ba"
SURNAME_SHA256 = "3cf460768b310aa39dc86eb8eeb609792f496c2ecb54fb559999255b980575bd"


def _base_first_name_data():
    return {
        "name": ["MARY", "JOHN", "LINDA"],
        "rank": [1, 2, 3],
        "count": [1000, 900, 800],
        "prop100k": [0.1, 0.09, 0.08],
        "cum_prop100k": [0.1, 0.19, 0.27],
        "pctwhite": [50.0, 60.0, 70.0],
        "pctblack": [20.0, 20.0, 10.0],
        "pctapi": [5.0, 5.0, 5.0],
        "pctaian": [5.0, 5.0, 5.0],
        "pct2prace": [10.0, 5.0, 5.0],
        "pcthispanic": [10.0, 5.0, 5.0],
        "pctmale": [60.0, 90.0, 5.0],
        "pctfemale": [40.0, 10.0, 95.0],
    }


def _base_surname_data(n=3):
    names = ["SMITH", "JOHNSON", "WILLIAMS", "BROWN"]
    ranks = [1, 2, 3, 4]
    counts = [5000, 4000, 3000, 2000]
    return {
        "name": names[:n],
        "rank": ranks[:n],
        "count": counts[:n],
        "prop100k": [0.5, 0.4, 0.3, 0.2][:n],
        "cum_prop100k": [0.5, 0.9, 1.2, 1.4][:n],
        "pctwhite": [60.0, 70.0, 80.0, 50.0][:n],
        "pctblack": [10.0, 10.0, 5.0, 20.0][:n],
        "pctapi": [5.0, 5.0, 5.0, 5.0][:n],
        "pctaian": [5.0, 5.0, 5.0, 5.0][:n],
        "pct2prace": [10.0, 5.0, 3.0, 10.0][:n],
        "pcthispanic": [10.0, 5.0, 2.0, 10.0][:n],
    }


def _write_table(path: Path, data: dict, schema: pa.Schema) -> None:
    pq.write_table(pa.Table.from_pydict(data, schema=schema), path)


def _write_good_pair(
    tmp_path: Path, first_data=None, surname_data=None
) -> tuple[Path, Path]:
    first_path = tmp_path / FIRST_NAME_ARTIFACT
    surname_path = tmp_path / SURNAME_ARTIFACT
    _write_table(first_path, first_data or _base_first_name_data(), FIRST_NAME_SCHEMA)
    _write_table(surname_path, surname_data or _base_surname_data(), SURNAME_SCHEMA)
    return first_path, surname_path


# ---------------------------------------------------------------------------
# Packaged artifact facts
# ---------------------------------------------------------------------------


def test_packaged_bytes_match_audited_digests() -> None:
    from importlib.resources import as_file, files

    resource = files("realistic_us_name_generator.data.census")
    for name, expected in (
        (ORIGINAL_FIRST_NAME_ARTIFACT, FIRST_NAME_SHA256),
        (ORIGINAL_SURNAME_ARTIFACT, SURNAME_SHA256),
    ):
        with as_file(resource.joinpath(name)) as path:
            assert hashlib.sha256(path.read_bytes()).hexdigest() == expected


def test_expected_revision_and_counts() -> None:
    clear_prepared_tables_cache()
    tables = get_prepared_tables()
    assert tables.first_names.names.size == 53610
    assert tables.surnames.names.size == 156617
    assert tables.data_revision == EXPECTED_REVISION


def test_aggregate_row_present_in_artifact_but_excluded() -> None:
    tables = get_prepared_tables()
    sampleable = set(tables.first_names.names.tolist())
    assert "ALL OTHER NAMES" not in sampleable
    assert len(sampleable) == 53610


def test_all_cdfs_end_at_exactly_one() -> None:
    tables = get_prepared_tables()
    assert tables.first_names.count_cdf[-1] == 1.0
    assert np.all(tables.first_names.race_cdf[:, -1] == 1.0)
    assert np.all(tables.first_names.sex_cdf[:, -1] == 1.0)
    assert np.all(tables.surnames.category_cdf[:, -1] == 1.0)


def test_prepared_arrays_are_immutable() -> None:
    tables = get_prepared_tables()
    for array in (
        tables.first_names.count_cdf,
        tables.first_names.counts,
        tables.first_names.race_cdf,
        tables.first_names.race_shares,
        tables.surnames.category_cdf,
    ):
        with pytest.raises((ValueError, TypeError)):
            array[0] = 999.0


def test_every_category_and_sex_has_positive_support() -> None:
    from realistic_us_name_generator._constants import (
        RACE_ETHNICITY_CATEGORIES,
        SEX_CATEGORIES,
    )

    tables = get_prepared_tables()
    counts = tables.first_names.counts
    for i in range(len(RACE_ETHNICITY_CATEGORIES)):
        assert (counts * tables.first_names.race_shares[:, i]).sum() > 0
    for i in range(len(SEX_CATEGORIES)):
        assert (counts * tables.first_names.sex_shares[:, i]).sum() > 0
    for category_cdf in tables.surnames.category_cdf:
        assert np.all(np.diff(category_cdf) >= 0)


def test_rows_normalized_to_sum_one() -> None:
    tables = get_prepared_tables()
    assert np.allclose(tables.first_names.race_shares.sum(axis=1), 1.0, atol=1e-9)
    assert np.allclose(tables.first_names.sex_shares.sum(axis=1), 1.0, atol=1e-9)


# ---------------------------------------------------------------------------
# Data revision
# ---------------------------------------------------------------------------


def test_revision_changes_when_bytes_change() -> None:
    first = compute_data_revision(b"aaa", b"bbb")
    changed = compute_data_revision(b"aaa", b"bbc")
    changed_first = compute_data_revision(b"aac", b"bbb")
    assert first != changed
    assert first != changed_first


def test_revision_changes_when_schema_version_changes() -> None:
    first = compute_data_revision(b"aaa", b"bbb")
    changed = compute_data_revision(b"aaa", b"bbb", first_name_schema_version="2")
    assert first != changed


def test_revision_is_sha256_prefixed_lowercase_hex() -> None:
    revision = compute_data_revision(b"aaa", b"bbb")
    hex_part = revision[len("sha256:") :]
    assert revision.startswith("sha256:")
    assert len(hex_part) == 64
    assert all(char in "0123456789abcdef" for char in hex_part)


# ---------------------------------------------------------------------------
# Internal branch tests
# ---------------------------------------------------------------------------


def test_null_name_rejected() -> None:
    column = pa.chunked_array([pa.array(["MARY", None], type=pa.string())])
    with pytest.raises(DataIntegrityError):
        _names_array(column, FIRST_NAME_ARTIFACT)


def test_empty_name_rejected() -> None:
    column = pa.chunked_array([pa.array(["MARY", "   "], type=pa.string())])
    with pytest.raises(DataIntegrityError):
        _names_array(column, FIRST_NAME_ARTIFACT)


def test_non_string_name_rejected() -> None:
    column = pa.chunked_array([pa.array([1, 2], type=pa.int64())])
    with pytest.raises(DataIntegrityError):
        _names_array(column, FIRST_NAME_ARTIFACT)


def test_duplicate_names_rejected() -> None:
    column = pa.chunked_array([pa.array(["mary", "MARY"], type=pa.string())])
    with pytest.raises(DataIntegrityError):
        _names_array(column, FIRST_NAME_ARTIFACT)


def test_non_finite_count_rejected() -> None:
    column = pa.chunked_array([pa.array([1.0, float("nan")], type=pa.float64())])
    with pytest.raises(DataIntegrityError):
        _count_array(column, FIRST_NAME_ARTIFACT)


def test_negative_count_rejected() -> None:
    column = pa.chunked_array([pa.array([1.0, -2.0], type=pa.float64())])
    with pytest.raises(DataIntegrityError):
        _count_array(column, FIRST_NAME_ARTIFACT)


# ---------------------------------------------------------------------------
# Malformed-file rejection via the real loader
# ---------------------------------------------------------------------------


def _mutated_schema(
    base: pa.Schema,
    *,
    drop=None,
    add=None,
    reorder=None,
    metadata=None,
    nullability=None,
):
    fields = list(base)
    if drop:
        fields = [f for f in fields if f.name not in drop]
    if add:
        fields = fields + add
    if reorder:
        names = list(reorder)
        by_name = {f.name: f for f in fields}
        fields = [by_name[n] for n in names]
    if nullability:
        by_name = {f.name: f for f in fields}
        for name, nullable in nullability.items():
            f = by_name[name]
            by_name[name] = pa.field(name, f.type, nullable=nullable)
        fields = [by_name[f.name] for f in fields]
    metadata = metadata if metadata is not None else base.metadata
    return pa.schema(fields, metadata=metadata)


def test_reject_missing_field(tmp_path) -> None:
    first, surname = _write_good_pair(tmp_path)
    schema = _mutated_schema(FIRST_NAME_SCHEMA, drop=["pctwhite"])
    data = {k: v for k, v in _base_first_name_data().items() if k != "pctwhite"}
    _write_table(first, data, schema)
    with pytest.raises(DataIntegrityError):
        _prepare_from_paths(first, surname)


def test_reject_extra_field(tmp_path) -> None:
    first, surname = _write_good_pair(tmp_path)
    extra = pa.field("pctextra", pa.float64())
    schema = _mutated_schema(FIRST_NAME_SCHEMA, add=[extra])
    data = dict(_base_first_name_data())
    data["pctextra"] = [1.0, 1.0, 1.0]
    _write_table(first, data, schema)
    with pytest.raises(DataIntegrityError):
        _prepare_from_paths(first, surname)


def test_reject_wrong_field_order(tmp_path) -> None:
    first, surname = _write_good_pair(tmp_path)
    names = [f.name for f in FIRST_NAME_SCHEMA]
    white = names.index("pctwhite")
    black = names.index("pctblack")
    names[white], names[black] = names[black], names[white]
    schema = _mutated_schema(FIRST_NAME_SCHEMA, reorder=names)
    _write_table(first, _base_first_name_data(), schema)
    with pytest.raises(DataIntegrityError):
        _prepare_from_paths(first, surname)


def test_reject_wrong_arrow_type(tmp_path) -> None:
    first, surname = _write_good_pair(tmp_path)
    fields = []
    for f in FIRST_NAME_SCHEMA:
        if f.name == "rank":
            fields.append(pa.field("rank", pa.float64(), nullable=True))
        else:
            fields.append(f)
    schema = pa.schema(fields, metadata=FIRST_NAME_SCHEMA.metadata)
    data = dict(_base_first_name_data())
    data["rank"] = [1.5, 2.5, 3.5]
    _write_table(first, data, schema)
    with pytest.raises(DataIntegrityError):
        _prepare_from_paths(first, surname)


def test_reject_nullability_mismatch(tmp_path) -> None:
    first, surname = _write_good_pair(tmp_path)
    schema = _mutated_schema(FIRST_NAME_SCHEMA, nullability={"rank": False})
    _write_table(first, _base_first_name_data(), schema)
    with pytest.raises(DataIntegrityError):
        _prepare_from_paths(first, surname)


def test_reject_schema_metadata_mismatch(tmp_path) -> None:
    first, surname = _write_good_pair(tmp_path)
    schema = _mutated_schema(
        FIRST_NAME_SCHEMA,
        metadata={
            b"ethnicolr.schema_version": b"2",
            b"ethnicolr.table": b"census-first-name",
        },
    )
    _write_table(first, _base_first_name_data(), schema)
    with pytest.raises(DataIntegrityError):
        _prepare_from_paths(first, surname)


def test_reject_negative_percentage(tmp_path) -> None:
    first, surname = _write_good_pair(tmp_path)
    data = _base_first_name_data()
    data["pctwhite"] = [-5.0, 60.0, 70.0]
    _write_table(first, data, FIRST_NAME_SCHEMA)
    with pytest.raises(DataIntegrityError):
        _prepare_from_paths(first, surname)


def test_reject_nan_percentage(tmp_path) -> None:
    first, surname = _write_good_pair(tmp_path)
    data = _base_first_name_data()
    data["pctwhite"] = [float("nan"), 60.0, 70.0]
    _write_table(first, data, FIRST_NAME_SCHEMA)
    with pytest.raises(DataIntegrityError):
        _prepare_from_paths(first, surname)


def test_reject_negative_count(tmp_path) -> None:
    first, surname = _write_good_pair(tmp_path)
    data = _base_first_name_data()
    data["count"] = [1000, -900, 800]
    _write_table(first, data, FIRST_NAME_SCHEMA)
    with pytest.raises(DataIntegrityError):
        _prepare_from_paths(first, surname)


def test_reject_row_with_nonpositive_total_share(tmp_path) -> None:
    first, surname = _write_good_pair(tmp_path)
    data = _base_first_name_data()
    for column in (
        "pctwhite",
        "pctblack",
        "pctapi",
        "pctaian",
        "pct2prace",
        "pcthispanic",
    ):
        data[column][0] = 0.0
    _write_table(first, data, FIRST_NAME_SCHEMA)
    with pytest.raises(DataIntegrityError):
        _prepare_from_paths(first, surname)


def test_reject_category_with_no_positive_support(tmp_path) -> None:
    first, surname = _write_good_pair(tmp_path)
    data = _base_first_name_data()
    for column in (
        "pctwhite",
        "pctblack",
        "pctapi",
        "pctaian",
        "pct2prace",
        "pcthispanic",
    ):
        data[column] = [0.0, 0.0, 0.0]
    data["pctwhite"] = [100.0, 100.0, 100.0]
    _write_table(first, data, FIRST_NAME_SCHEMA)
    with pytest.raises(DataIntegrityError):
        _prepare_from_paths(first, surname)


def test_reject_aggregate_row_in_surname_table(tmp_path) -> None:
    data = _base_surname_data(n=4)
    data["name"] = ["SMITH", "JOHNSON", "WILLIAMS", "ALL OTHER NAMES"]
    data["count"] = [5000, 4000, 3000, 999]
    first, surname = _write_good_pair(tmp_path, surname_data=data)
    with pytest.raises(DataIntegrityError):
        _prepare_from_paths(first, surname)


def test_aggregate_first_name_row_is_excluded(tmp_path) -> None:
    data = _base_first_name_data()
    data["name"] = ["MARY", "JOHN", "LINDA", "ALL OTHER NAMES"]
    data["rank"] = [1, 2, 3, None]
    data["count"] = [1000, 900, 800, 50000]
    data["prop100k"] = [0.1, 0.09, 0.08, 0.0]
    data["cum_prop100k"] = [0.1, 0.19, 0.27, 1.0]
    for column in (
        "pctwhite",
        "pctblack",
        "pctapi",
        "pctaian",
        "pct2prace",
        "pcthispanic",
        "pctmale",
        "pctfemale",
    ):
        data[column].append(data[column][-1])
    first, surname = _write_good_pair(tmp_path, first_data=data)
    tables = _prepare_from_paths(first, surname)
    assert tables.first_names.names.size == 3
    assert "ALL OTHER NAMES" not in tables.first_names.names.tolist()
    assert (tables.first_names.counts == np.array([1000.0, 900.0, 800.0])).all()


def test_lru_cache_returns_same_object() -> None:
    clear_prepared_tables_cache()
    assert get_prepared_tables() is get_prepared_tables()
    clear_prepared_tables_cache()
