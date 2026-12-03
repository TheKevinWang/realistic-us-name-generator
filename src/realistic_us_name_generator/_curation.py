"""Conservative, role-specific decisions for the complete source-data audit."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

ORIGINAL_FIRST_NAME_ARTIFACT = "census_2020_first_names.parquet"
ORIGINAL_SURNAME_ARTIFACT = "census_2020.parquet"
CLEANED_FIRST_NAME_ARTIFACT = "census_2020_first_names_cleaned.parquet"
CLEANED_SURNAME_ARTIFACT = "census_2020_cleaned.parquet"
POLICY_ARTIFACT = "curation_policy.json"
MANIFEST_ARTIFACT = "curation_manifest.json"
ROLES = ("first_name", "surname")


@dataclass(frozen=True)
class CurationDecision:
    """A policy decision, not independent verification of a personal name."""

    status: str
    rule: str
    reason: str


def read_policy(raw: bytes) -> dict[str, Any]:
    """Reject malformed or ambiguous policy definitions before building data."""
    policy = json.loads(raw)
    if (
        not isinstance(policy, dict)
        or type(policy.get("schema_version")) is not int
        or policy["schema_version"] != 1
    ):
        raise ValueError("curation policy must be an object with schema_version 1")
    if not isinstance(policy.get("policy_revision"), str):
        raise ValueError("curation policy needs a string policy_revision")
    exclusions = policy.get("exclusions")
    if not isinstance(exclusions, dict) or set(exclusions) != set(ROLES):
        raise ValueError("curation exclusions must define first_name and surname")
    for role in ROLES:
        entries = exclusions[role]
        if not isinstance(entries, dict):
            raise ValueError(f"{role} exclusions must be an object")
        for name, decision in entries.items():
            if not isinstance(name, str) or not name or name != name.strip().upper():
                raise ValueError("exclusion names must be nonempty normalized strings")
            if not isinstance(decision, dict) or set(decision) != {"rule", "reason"}:
                raise ValueError(f"{role} {name}: exclusion needs rule and reason")
            if any(
                not isinstance(value, str) or not value.strip()
                for value in decision.values()
            ):
                raise ValueError(f"{role} {name}: rule and reason must be nonempty")
    for key in ("review_terms", "review_fragments"):
        terms = policy.get(key)
        if not isinstance(terms, list) or any(
            not isinstance(term, str) or not term or term != term.strip().upper()
            for term in terms
        ):
            raise ValueError(f"{key} must contain nonempty normalized strings")
        if len(set(terms)) != len(terms):
            raise ValueError(f"{key} contains duplicates")
    return policy


def classify_name(name: str, role: str, policy: dict[str, Any]) -> CurationDecision:
    """Apply exact exclusions; retain ambiguous entries with a review flag."""
    if role not in ROLES:
        raise ValueError(f"unsupported name role: {role!r}")
    normalized = name.strip().upper()
    exclusion = policy["exclusions"][role].get(normalized)
    if exclusion is not None:
        return CurationDecision("exclude", exclusion["rule"], exclusion["reason"])
    if normalized in policy["review_terms"]:
        return CurationDecision(
            "review",
            "ambiguous_exact_term",
            "May be a generic label or a real name; retained pending role-specific evidence.",
        )
    if any(fragment in normalized for fragment in policy["review_fragments"]):
        return CurationDecision(
            "review",
            "placeholder_fragment",
            "Contains a possible placeholder spelling; retained pending review.",
        )
    if any(not char.isalpha() and char not in " '-" for char in normalized):
        return CurationDecision(
            "review",
            "unusual_characters",
            "Contains characters outside letters and name separators; retained pending review.",
        )
    return CurationDecision(
        "keep",
        "no_exclusion_rule",
        "No conservative curation rule matched; source-recorded, not independently verified.",
    )
