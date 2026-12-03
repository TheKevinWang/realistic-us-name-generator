"""Immutable output record."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class GeneratedName:
    """One generated full name with its sampling-strata metadata."""

    first_name: str
    last_name: str
    full_name: str
    race_ethnicity: str
    sex: str
    reference_population: str
    data_revision: str
