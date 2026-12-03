"""Complete-source coverage, conservative filtering, and reproducible builds."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from realistic_us_name_generator import generate_names
from realistic_us_name_generator._constants import RACE_ETHNICITY_CATEGORIES
from realistic_us_name_generator._curation import classify_name, read_policy
from scripts.clean_name_data import AUDIT_PATH, DATA_PATH, build_outputs, check_outputs

from .test_data import (
    FIRST_NAME_SCHEMA,
    SURNAME_SCHEMA,
    _base_first_name_data,
    _base_surname_data,
)

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / DATA_PATH
EXCLUDED = {
    "first_name": {"ALL OTHER NAMES", "BABY", "BOY", "GIRL", "MALE", "FEMALE"},
    "surname": {"ANONYMOUS", "TEST"},
}
ARTIFACTS = {
    "first_name": (
        "census_2020_first_names.parquet",
        "census_2020_first_names_cleaned.parquet",
    ),
    "surname": ("census_2020.parquet", "census_2020_cleaned.parquet"),
}


@pytest.fixture(scope="module")
def policy():
    return read_policy((DATA / "curation_policy.json").read_bytes())


@pytest.fixture(scope="module")
def audit():
    return pq.read_table(ROOT / AUDIT_PATH / "name_audit.parquet").to_pylist()


@pytest.mark.parametrize("role", ARTIFACTS)
def test_every_source_row_audited_and_retained_cells_unchanged(role, audit) -> None:
    original, cleaned = ARTIFACTS[role]
    source = pq.read_table(DATA / original)
    retained = pq.read_table(DATA / cleaned)
    rows = [row for row in audit if row["role"] == role]
    assert len(rows) == source.num_rows
    assert [row["source_index"] for row in rows] == list(range(source.num_rows))
    assert [row["name"] for row in rows] == source["name"].to_pylist()
    assert [row["count"] for row in rows] == source["count"].to_pylist()
    assert {row["name"] for row in rows if row["status"] == "exclude"} == EXCLUDED[role]
    indices = [row["source_index"] for row in rows if row["status"] != "exclude"]
    assert source.take(pa.array(indices)).equals(retained, check_metadata=True)
    assert all(row["rule"] and row["reason"] for row in rows)


def test_logs_match_complete_audit_and_review_entries_remain(audit) -> None:
    assert len(audit) == 210235
    for status, filename, count in (
        ("exclude", "exclusions.csv", 8),
        ("review", "review.csv", 38),
    ):
        with (ROOT / AUDIT_PATH / filename).open(encoding="utf-8", newline="") as fh:
            log = list(csv.DictReader(fh))
        expected = [row for row in audit if row["status"] == status]
        assert len(log) == len(expected) == count
        assert log == [
            {key: str(value) for key, value in row.items()} for row in expected
        ]
    for role, (_, cleaned) in ARTIFACTS.items():
        names = set(pq.read_table(DATA / cleaned)["name"].to_pylist())
        assert {
            row["name"]
            for row in audit
            if row["role"] == role and row["status"] == "review"
        } <= names


@pytest.mark.parametrize(
    ("role", "names"),
    [
        (
            "first_name",
            {"JAMES", "THOMAS", "LEE", "JO", "LI", "SON", "MALEK", "MALENA", "EMMALEE"},
        ),
        (
            "surname",
            {
                "JAMES",
                "THOMAS",
                "LEE",
                "LI",
                "NG",
                "PERSON",
                "CHILD",
                "HOUSEHOLDER",
                "MALE",
                "DOE",
            },
        ),
    ],
)
def test_legitimate_overlap_short_names_and_substrings_preserved(role, names) -> None:
    retained = set(pq.read_table(DATA / ARTIFACTS[role][1])["name"].to_pylist())
    assert names <= retained


def test_policy_is_role_specific_and_fragments_only_flag_for_review(policy) -> None:
    assert classify_name("male", "first_name", policy).status == "exclude"
    assert classify_name("MALE", "surname", policy).status == "review"
    assert classify_name("MALEK", "first_name", policy).status == "keep"
    assert classify_name("UNKNOWNPERSON", "first_name", policy).status == "review"
    assert classify_name("A1", "first_name", policy).status == "review"
    with pytest.raises(ValueError, match="unsupported name role"):
        classify_name("MARY", "full_name", policy)


@pytest.mark.parametrize(
    "change",
    [
        {"schema_version": 2},
        {"exclusions": {}},
        {
            "exclusions": {
                "first_name": {"mary": {"rule": "x", "reason": "y"}},
                "surname": {},
            }
        },
        {"review_terms": ["DOE", "DOE"]},
        {"review_fragments": ["unknown"]},
    ],
)
def test_malformed_policy_rejected(policy, change) -> None:
    with pytest.raises(ValueError):
        read_policy(json.dumps({**policy, **change}).encode())


def test_manifest_accounts_for_originals_cleaned_data_policy_and_all_outputs() -> None:
    manifest = json.loads((DATA / "curation_manifest.json").read_bytes())
    summary = json.loads((ROOT / AUDIT_PATH / "summary.json").read_bytes())
    assert manifest["tables"] == summary["tables"]
    assert manifest["audited_rows"] == 210235
    assert (
        manifest["policy_sha256"]
        == hashlib.sha256((DATA / "curation_policy.json").read_bytes()).hexdigest()
    )
    for path, digest in manifest["derived_sha256"].items():
        assert hashlib.sha256((ROOT / path).read_bytes()).hexdigest() == digest
    for role, (original, cleaned) in ARTIFACTS.items():
        table = summary["tables"][role]
        assert (
            table["source_sha256"]
            == hashlib.sha256((DATA / original).read_bytes()).hexdigest()
        )
        assert (
            table["cleaned_sha256"]
            == hashlib.sha256((DATA / cleaned).read_bytes()).hexdigest()
        )
        assert (
            table["source_count"]
            == table["cleaned_count"] + table["excluded_count_including_aggregate"]
        )
        assert table["source_rows"] == table["cleaned_rows"] + table["excluded_rows"]
    assert summary["tables"]["first_name"]["excluded_count_without_aggregate"] == 97347
    assert summary["tables"]["surname"]["excluded_count_without_aggregate"] == 2596


def test_full_rebuild_matches_all_committed_outputs() -> None:
    outputs = build_outputs(DATA, (DATA / "curation_policy.json").read_bytes())
    assert check_outputs(ROOT, outputs) == []
    audit = pq.read_table(
        io.BytesIO(outputs[(AUDIT_PATH / "name_audit.parquet").as_posix()])
    )
    assert audit.num_rows == 210235


def test_cleanup_rebuilds_from_checkout_without_native_extension(tmp_path) -> None:
    package_path = DATA_PATH.parent.parent
    shutil.copytree(
        ROOT / package_path,
        tmp_path / package_path,
        ignore=shutil.ignore_patterns(
            "*.pyd", "*.so", "*_cleaned.parquet", "__pycache__"
        ),
    )
    script = tmp_path / "scripts" / "clean_name_data.py"
    script.parent.mkdir()
    shutil.copyfile(ROOT / "scripts" / script.name, script)
    result = subprocess.run(
        [sys.executable, str(script)], cwd=tmp_path, capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr
    assert "Built cleanup for 210,235 source rows." in result.stdout
    for _, cleaned in ARTIFACTS.values():
        assert (tmp_path / DATA_PATH / cleaned).read_bytes() == (
            DATA / cleaned
        ).read_bytes()


def test_build_rejects_policy_that_keeps_aggregate() -> None:
    policy = json.loads((DATA / "curation_policy.json").read_bytes())
    del policy["exclusions"]["first_name"]["ALL OTHER NAMES"]
    with pytest.raises(ValueError, match="must exclude ALL OTHER NAMES"):
        build_outputs(DATA, json.dumps(policy).encode())


def test_check_reports_missing_and_stale_files_without_writing(tmp_path) -> None:
    (tmp_path / "current").write_bytes(b"same")
    (tmp_path / "stale").write_bytes(b"old")
    assert check_outputs(
        tmp_path, {"current": b"same", "stale": b"new", "missing": b"new"}
    ) == ["stale", "missing"]
    assert (tmp_path / "stale").read_bytes() == b"old"
    assert not (tmp_path / "missing").exists()


def _toy_source(tmp_path, policy):
    pq.write_table(
        pa.Table.from_pydict(_base_first_name_data(), schema=FIRST_NAME_SCHEMA),
        tmp_path / ARTIFACTS["first_name"][0],
    )
    pq.write_table(
        pa.Table.from_pydict(_base_surname_data(), schema=SURNAME_SCHEMA),
        tmp_path / ARTIFACTS["surname"][0],
    )
    return {
        **policy,
        "exclusions": {
            "first_name": {"MARY": {"rule": "fixture", "reason": "Test exclusion"}},
            "surname": {},
        },
    }


def test_build_is_deterministic_and_does_not_change_sources(tmp_path, policy) -> None:
    toy_policy = _toy_source(tmp_path, policy)
    originals = {name: (tmp_path / name).read_bytes() for name, _ in ARTIFACTS.values()}
    policy_bytes = json.dumps(toy_policy).encode()
    assert build_outputs(tmp_path, policy_bytes) == build_outputs(
        tmp_path, policy_bytes
    )
    assert originals == {name: (tmp_path / name).read_bytes() for name in originals}


def test_misspelled_exclusion_and_empty_population_fail_before_writing(
    tmp_path, policy
) -> None:
    toy_policy = _toy_source(tmp_path, policy)
    toy_policy["exclusions"]["first_name"] = {
        "MARRY": {"rule": "fixture", "reason": "Typo"}
    }
    with pytest.raises(ValueError, match="absent from source"):
        build_outputs(tmp_path, json.dumps(toy_policy).encode())
    toy_policy["exclusions"]["first_name"] = {
        name: {"rule": "fixture", "reason": "Remove all"}
        for name in ("MARY", "JOHN", "LINDA")
    }
    with pytest.raises(ValueError, match="no positive first_name population"):
        build_outputs(tmp_path, json.dumps(toy_policy).encode())
    assert not (tmp_path / "census_2020_first_names_cleaned.parquet").exists()


@pytest.mark.parametrize("category", [None, *RACE_ETHNICITY_CATEGORIES])
@pytest.mark.parametrize("sex", [None, "male", "female"])
def test_all_generation_paths_use_cleaned_names(category, sex) -> None:
    for record in generate_names(
        count=100, race_ethnicity=category, sex=sex, seed=2020
    ):
        assert record.first_name.upper() not in EXCLUDED["first_name"]
        assert record.last_name.upper() not in EXCLUDED["surname"]


def test_regression_seed_no_longer_returns_generic_first_name() -> None:
    assert generate_names(count=5, seed=2020)[4].full_name == "Benjamin Delacruz"
