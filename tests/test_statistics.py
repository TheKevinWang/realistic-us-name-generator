"""Statistical acceptance tests with fixed seeds and source-derived expectations."""

from __future__ import annotations

import math

import pytest

from realistic_us_name_generator import generate_names
from realistic_us_name_generator._constants import (
    RACE_ETHNICITY_CATEGORIES,
    SEX_CATEGORIES,
)

from . import helpers

pytestmark = pytest.mark.statistical


def _empirical_counts(
    seed: int,
    total: int,
    *,
    race_ethnicity: str | None = None,
    sex: str | None = None,
    key,
    chunk: int = 25_000,
) -> dict:
    counts: dict = {}
    generated = 0
    part = 0
    while generated < total:
        n = min(chunk, total - generated)
        records = generate_names(
            count=n,
            seed=seed + part,
            race_ethnicity=race_ethnicity,
            sex=sex,
        )
        for record in records:
            k = key(record)
            counts[k] = counts.get(k, 0) + 1
        generated += n
        part += 1
    return counts


def _bucket_expected(names, probs, bucket_list) -> dict[str, float]:
    lookup = {name: i for i, name in enumerate(names)}
    expected = {name: 0.0 for name in bucket_list}
    for name in bucket_list:
        index = lookup.get(name)
        if index is not None:
            expected[name] = float(probs[index])
    expected["other"] = 1.0 - sum(expected.values())
    return expected


def _bucket_observed(counts: dict, bucket_list) -> dict[str, float]:
    total = sum(counts.values())
    observed = {name: counts.get(name, 0) / total for name in bucket_list}
    observed["other"] = 1.0 - sum(observed.values())
    return observed


def _total_variation(observed: dict[str, float], expected: dict[str, float]) -> float:
    assert set(observed) == set(expected)
    return 0.5 * sum(abs(observed[k] - expected[k]) for k in observed)


def test_unconstrained_marginals() -> None:
    total = 250_000
    counts = _empirical_counts(seed=1, total=total, key=lambda r: r.race_ethnicity)
    targets = helpers.category_target()
    for category in RACE_ETHNICITY_CATEGORIES:
        observed = counts[category] / total
        target = targets[category]
        se = math.sqrt(target * (1 - target) / total)
        assert abs(observed - target) <= 5 * se + 0.0001, (
            f"category {category}: observed={observed:.6f} target={target:.6f} tolerance={5 * se + 0.0001:.6f}"
        )

    sex_counts = _empirical_counts(seed=11, total=total, key=lambda r: r.sex)
    sex_targets = helpers.sex_target()
    for sex in SEX_CATEGORIES:
        observed = sex_counts[sex] / total
        target = sex_targets[sex]
        se = math.sqrt(target * (1 - target) / total)
        assert abs(observed - target) <= 5 * se + 0.0001, (
            f"sex {sex}: observed={observed:.6f} target={target:.6f} tolerance={5 * se + 0.0001:.6f}"
        )


@pytest.mark.parametrize("category", RACE_ETHNICITY_CATEGORIES)
def test_surname_bucket_per_category(category: str) -> None:
    total = 100_000
    counts = _empirical_counts(
        seed=101,
        total=total,
        race_ethnicity=category,
        key=lambda r: r.last_name.upper(),
    )
    names, probs = helpers.surname_category_probs(category)
    expected = _bucket_expected(names, probs, helpers.COMMON_SURNAMES)
    observed = _bucket_observed(counts, helpers.COMMON_SURNAMES)
    tv = _total_variation(observed, expected)
    assert tv < 0.01, f"category {category}: TVD={tv:.5f} (expected bucket dist)"

    first_names, first_probs = helpers.conditional_first_name_probs(
        race_ethnicity=category
    )
    expected_first = _bucket_expected(
        first_names, first_probs, helpers.COMMON_FIRST_NAMES
    )
    first_counts = _empirical_counts(
        seed=201 + RACE_ETHNICITY_CATEGORIES.index(category),
        total=total,
        race_ethnicity=category,
        key=lambda r: r.first_name.upper(),
    )
    observed_first = _bucket_observed(first_counts, helpers.COMMON_FIRST_NAMES)
    first_tv = _total_variation(observed_first, expected_first)
    assert first_tv < 0.01, f"category {category} first names: TVD={first_tv:.5f}"


@pytest.mark.parametrize("sex", SEX_CATEGORIES)
def test_first_name_bucket_per_sex(sex: str) -> None:
    total = 100_000
    names, probs = helpers.conditional_first_name_probs(sex=sex)
    expected = _bucket_expected(names, probs, helpers.COMMON_FIRST_NAMES)
    counts = _empirical_counts(
        seed=301 + SEX_CATEGORIES.index(sex),
        total=total,
        sex=sex,
        key=lambda r: r.first_name.upper(),
    )
    observed = _bucket_observed(counts, helpers.COMMON_FIRST_NAMES)
    tv = _total_variation(observed, expected)
    assert tv < 0.01, f"sex {sex}: TVD={tv:.5f}"


def test_first_name_bucket_unconstrained() -> None:
    total = 100_000
    names, probs = helpers.first_name_marginal()
    expected = _bucket_expected(names, probs, helpers.COMMON_FIRST_NAMES)
    counts = _empirical_counts(
        seed=401, total=total, key=lambda r: r.first_name.upper()
    )
    observed = _bucket_observed(counts, helpers.COMMON_FIRST_NAMES)
    tv = _total_variation(observed, expected)
    assert tv < 0.01, f"unconstrained first names: TVD={tv:.5f}"


def test_first_name_bucket_both_constraints() -> None:
    total = 100_000
    names, probs = helpers.conditional_first_name_probs(
        race_ethnicity="hispanic", sex="female"
    )
    expected = _bucket_expected(names, probs, helpers.COMMON_FIRST_NAMES)
    counts = _empirical_counts(
        seed=501,
        total=total,
        race_ethnicity="hispanic",
        sex="female",
        key=lambda r: r.first_name.upper(),
    )
    observed = _bucket_observed(counts, helpers.COMMON_FIRST_NAMES)
    tv = _total_variation(observed, expected)
    assert tv < 0.01, f"hispanic+female first names: TVD={tv:.5f}"
