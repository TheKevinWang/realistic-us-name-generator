"""Library API behavior tests."""

from __future__ import annotations

import dataclasses
import pickle
import random
from dataclasses import FrozenInstanceError

import numpy as np
import pytest

from realistic_us_name_generator import (
    GeneratedName,
    generate_names,
)
from realistic_us_name_generator._constants import (
    RACE_ETHNICITY_CATEGORIES,
    REFERENCE_POPULATION,
    SEX_CATEGORIES,
)

from .helpers import load_first_names, load_surnames


def test_default_generation_returns_one_record() -> None:
    records = generate_names()
    assert isinstance(records, list)
    assert len(records) == 1
    record = records[0]
    assert isinstance(record, GeneratedName)
    assert record.full_name == f"{record.first_name} {record.last_name}"


def test_requested_count() -> None:
    assert len(generate_names(count=7, seed=1)) == 7


@pytest.mark.parametrize("category", RACE_ETHNICITY_CATEGORIES)
def test_each_category_constraint(category: str) -> None:
    records = generate_names(count=25, race_ethnicity=category, seed=99)
    assert all(record.race_ethnicity == category for record in records)
    assert all(record.sex in SEX_CATEGORIES for record in records)


@pytest.mark.parametrize("sex", SEX_CATEGORIES)
def test_each_sex_constraint(sex: str) -> None:
    records = generate_names(count=25, sex=sex, seed=99)
    assert all(record.sex == sex for record in records)
    assert all(record.race_ethnicity in RACE_ETHNICITY_CATEGORIES for record in records)


def test_both_constraints() -> None:
    records = generate_names(count=25, race_ethnicity="hispanic", sex="female", seed=99)
    assert all(record.race_ethnicity == "hispanic" for record in records)
    assert all(record.sex == "female" for record in records)


def test_metadata_is_stable_across_call() -> None:
    records = generate_names(count=5, seed=2020)
    revisions = {record.data_revision for record in records}
    populations = {record.reference_population for record in records}
    assert revisions == {
        "sha256:b4eea1b231882ce356bf9a896a46bef097388197e543c5be66f52cee3effca26"
    }
    assert populations == {REFERENCE_POPULATION}


def test_immutable_records() -> None:
    record = generate_names(seed=1)[0]
    with pytest.raises(FrozenInstanceError):
        record.first_name = "X"  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        record.sex = "male"  # type: ignore[misc]


def test_generated_parts_are_attested() -> None:
    first_names, _ = load_first_names()
    surnames, _ = load_surnames()
    first_set = set(first_names.tolist())
    surname_set = set(surnames.tolist())
    for record in generate_names(count=300, seed=42):
        assert record.first_name.upper() in first_set
        assert record.last_name.upper() in surname_set


def test_duplicates_allowed() -> None:
    records = generate_names(count=2000, seed=7)
    assert len(records) == 2000
    assert len({record.full_name for record in records}) < 2000


def test_global_random_states_unchanged() -> None:
    py_state = random.getstate()
    np_state = pickle.dumps(np.random.get_state())
    generate_names(count=50, seed=1234)
    assert random.getstate() == py_state
    assert pickle.dumps(np.random.get_state()) == np_state


@pytest.mark.parametrize(
    "bad_count",
    [0, -3, True, 1.5, "3", None],
)
def test_invalid_count(bad_count) -> None:
    with pytest.raises(ValueError):
        generate_names(count=bad_count)


@pytest.mark.parametrize(
    "bad_category", ["White", "hispanic ", "HISPANIC", "", "unknown"]
)
def test_invalid_category(bad_category) -> None:
    with pytest.raises(ValueError):
        generate_names(race_ethnicity=bad_category)


@pytest.mark.parametrize("bad_sex", ["Male", "MALE", "", "nonbinary"])
def test_invalid_sex(bad_sex) -> None:
    with pytest.raises(ValueError):
        generate_names(sex=bad_sex)


@pytest.mark.parametrize("bad_seed", [True, 1.5, -1, 2**128, "2020", "seed"])
def test_invalid_seed(bad_seed) -> None:
    with pytest.raises(ValueError):
        generate_names(seed=bad_seed)


def test_dataclass_field_order() -> None:
    assert [f.name for f in dataclasses.fields(GeneratedName)] == [
        "first_name",
        "last_name",
        "full_name",
        "race_ethnicity",
        "sex",
        "reference_population",
        "data_revision",
    ]
