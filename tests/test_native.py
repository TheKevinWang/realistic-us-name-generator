"""Python binding compatibility and concurrency checks for the shared core."""

from __future__ import annotations

import dataclasses
import struct
from concurrent.futures import ThreadPoolExecutor
from itertools import product

import pytest

from realistic_us_name_generator import (
    DataIntegrityError,
    UnsupportedConstraintError,
    _native,
    generate_names,
)
from realistic_us_name_generator._constants import (
    RACE_ETHNICITY_CATEGORIES,
    SEX_CATEGORIES,
)


def test_unconstrained_output_matches_rust_frozen_fixture() -> None:
    assert [
        (n.full_name, n.race_ethnicity, n.sex) for n in generate_names(3, seed=2020)
    ] == [
        ("Miguel Ruiz", "hispanic", "male"),
        ("Jennifer Grace", "white", "female"),
        ("Darlin Romero", "hispanic", "female"),
    ]


@pytest.mark.parametrize(
    ("race", "sex"),
    list(product((None, *RACE_ETHNICITY_CATEGORIES), (None, *SEX_CATEGORIES))),
)
def test_adapter_preserves_all_native_record_fields(race, sex) -> None:
    native = _native.generate_names(10, race_ethnicity=race, sex=sex, seed=2020)
    records = generate_names(10, race_ethnicity=race, sex=sex, seed=2020)
    assert [dataclasses.astuple(record) for record in records] == native
    assert all(race is None or record.race_ethnicity == race for record in records)
    assert all(sex is None or record.sex == sex for record in records)


@pytest.mark.parametrize("seed", [0, 2**64, 2**128 - 1])
def test_full_width_seed_is_repeatable(seed: int) -> None:
    assert generate_names(20, seed=seed) == generate_names(20, seed=seed)


def test_seed_high_bits_are_preserved() -> None:
    assert generate_names(20, seed=1) != generate_names(20, seed=1 + 2**64)


def test_concurrent_generation() -> None:
    # Cold initialization in a fresh process is covered by installed-wheel
    # tests; repeated concurrent calls must also preserve independent streams.
    def sample(seed: int):
        return generate_names(100, race_ethnicity="api", sex="female", seed=seed)

    seeds = list(range(8))
    with ThreadPoolExecutor(max_workers=8) as executor:
        actual = list(executor.map(sample, seeds))
    assert actual == [sample(seed) for seed in seeds]


def test_native_errors_are_public_errors() -> None:
    assert DataIntegrityError is _native.DataIntegrityError
    assert UnsupportedConstraintError is _native.UnsupportedConstraintError
    assert issubclass(DataIntegrityError, RuntimeError)
    assert issubclass(UnsupportedConstraintError, ValueError)
    with pytest.raises(ValueError):
        _native.generate_names(0)
    with pytest.raises(ValueError):
        _native.generate_names(1, race_ethnicity="White")


@pytest.mark.parametrize("exception", [DataIntegrityError, UnsupportedConstraintError])
def test_native_errors_propagate_unchanged(monkeypatch, exception) -> None:
    def fail(*args, **kwargs):
        raise exception("invalid test data")

    monkeypatch.setattr(_native, "generate_names", fail)
    with pytest.raises(exception, match="invalid test data"):
        generate_names()


def test_impossible_allocation_raises_memory_error() -> None:
    with pytest.raises(MemoryError):
        generate_names(2 ** (8 * struct.calcsize("P")) - 1)


def test_count_above_native_range_raises_value_error() -> None:
    with pytest.raises(ValueError, match="count must be at most"):
        generate_names(2 ** (8 * struct.calcsize("P")))


def test_batch_shares_provenance_strings() -> None:
    first, *rest = generate_names(10, seed=2020)
    assert all(
        record.reference_population is first.reference_population for record in rest
    )
    assert all(record.data_revision is first.data_revision for record in rest)
