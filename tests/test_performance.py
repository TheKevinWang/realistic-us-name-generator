"""Performance smoke and scaling tests (developer-machine sanity checks)."""

from __future__ import annotations

import statistics
import time

import pytest

from realistic_us_name_generator import generate_names

pytestmark = pytest.mark.performance


def test_smoke_10000_records_complete() -> None:
    records = generate_names(count=10_000, seed=123)
    assert len(records) == 10_000


def test_scaling_is_approximately_linear() -> None:
    def median_time(count: int, runs: int = 3) -> float:
        generate_names(count=count, seed=1)  # warm up data load
        times = []
        for _ in range(runs):
            start = time.perf_counter()
            generate_names(count=count, seed=1)
            times.append(time.perf_counter() - start)
        return statistics.median(times)

    small = median_time(5_000)
    large = median_time(20_000)
    ratio = large / small
    assert 2.5 <= ratio <= 6.0, (
        f"ratio of median times {ratio:.2f} (large={large:.4f}s small={small:.4f}s) "
        "indicates superlinear or degenerate runtime"
    )
