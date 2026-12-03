"""Rebuild or verify cleaned tables and the audit of every original source row.

Run from the checkout: python scripts/clean_name_data.py [--check]. Originals
are never overwritten. --check computes outputs in memory without writing.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

REPO_ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    # Running from a checkout only requires the Python development dependencies.
    sys.path.insert(0, str(REPO_ROOT / "src"))

from realistic_us_name_generator._curation import (  # noqa: E402
    CLEANED_FIRST_NAME_ARTIFACT,
    CLEANED_SURNAME_ARTIFACT,
    MANIFEST_ARTIFACT,
    ORIGINAL_FIRST_NAME_ARTIFACT,
    ORIGINAL_SURNAME_ARTIFACT,
    POLICY_ARTIFACT,
    classify_name,
    read_policy,
)
from realistic_us_name_generator._data import (  # noqa: E402
    ALL_OTHER_NAMES,
    FIRST_NAME_SCHEMA,
    SURNAME_SCHEMA,
    _prepare_from_paths,
)

DATA_PATH = Path("src/realistic_us_name_generator/data/census")
AUDIT_PATH = Path("docs/data_quality")
AUDIT_COLUMNS: tuple[str, ...] = (
    "role",
    "source_index",
    "name",
    "count",
    "status",
    "rule",
    "reason",
)
AUDIT_SCHEMA = pa.schema(
    [
        pa.field("role", pa.string(), nullable=False),
        pa.field("source_index", pa.int64(), nullable=False),
        pa.field("name", pa.string(), nullable=False),
        pa.field("count", pa.int64(), nullable=False),
        pa.field("status", pa.string(), nullable=False),
        pa.field("rule", pa.string(), nullable=False),
        pa.field("reason", pa.string(), nullable=False),
    ]
)


def _sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _parquet_bytes(table: pa.Table) -> bytes:
    out = io.BytesIO()
    pq.write_table(table, out, compression="zstd", version="2.6", row_group_size=65536)
    return out.getvalue()


def _json_bytes(value: Any) -> bytes:
    return (json.dumps(value, indent=2, sort_keys=True) + "\n").encode("utf-8")


def _csv_bytes(rows: list[dict[str, Any]]) -> bytes:
    out = io.StringIO(newline="")
    writer = csv.DictWriter(out, fieldnames=AUDIT_COLUMNS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue().encode("utf-8")


def _check_support(table: pa.Table, role: str) -> None:
    counts = np.asarray(table["count"].to_pylist(), dtype=np.float64)
    if table.num_rows == 0 or float(counts.sum()) <= 0:
        raise ValueError(f"curation leaves no positive {role} population")
    columns = ["pctwhite", "pctblack", "pctaian", "pctapi", "pct2prace", "pcthispanic"]
    if role == "first_name":
        columns.extend(("pctmale", "pctfemale"))
    for column in columns:
        shares = np.asarray(table[column].to_pylist(), dtype=np.float64)
        if float((counts * shares).sum()) <= 0:
            raise ValueError(f"curation leaves {role} with no support for {column}")


def build_outputs(source_dir: Path, policy_bytes: bytes) -> dict[str, bytes]:
    """Validate originals, classify every row, and serialize derived outputs."""
    policy = read_policy(policy_bytes)
    # Reuse the strict source validators before making any derived artifacts.
    _prepare_from_paths(
        source_dir / ORIGINAL_FIRST_NAME_ARTIFACT,
        source_dir / ORIGINAL_SURNAME_ARTIFACT,
    )
    outputs: dict[str, bytes] = {}
    audit: list[dict[str, Any]] = []
    tables_summary: dict[str, Any] = {}
    for role, original, cleaned, schema in (
        (
            "first_name",
            ORIGINAL_FIRST_NAME_ARTIFACT,
            CLEANED_FIRST_NAME_ARTIFACT,
            FIRST_NAME_SCHEMA,
        ),
        (
            "surname",
            ORIGINAL_SURNAME_ARTIFACT,
            CLEANED_SURNAME_ARTIFACT,
            SURNAME_SCHEMA,
        ),
    ):
        source_bytes = (source_dir / original).read_bytes()
        table = pq.read_table(io.BytesIO(source_bytes))
        if not table.schema.equals(schema, check_metadata=True):
            raise ValueError(f"{original}: unexpected schema")
        names = table["name"].to_pylist()
        counts = table["count"].to_pylist()
        normalized_names = {name.strip().upper() for name in names}
        exclusions = policy["exclusions"][role]
        missing = set(exclusions) - normalized_names
        if missing:
            raise ValueError(
                f"{role}: policy exclusions absent from source: {sorted(missing)}"
            )
        if ALL_OTHER_NAMES in normalized_names and ALL_OTHER_NAMES not in exclusions:
            raise ValueError(f"{role}: curation must exclude {ALL_OTHER_NAMES}")
        decisions = [classify_name(name, role, policy) for name in names]
        keep = [decision.status != "exclude" for decision in decisions]
        cleaned_table = table.filter(pa.array(keep))
        _check_support(cleaned_table, role)
        cleaned_bytes = _parquet_bytes(cleaned_table)
        outputs[(DATA_PATH / cleaned).as_posix()] = cleaned_bytes
        role_audit: list[dict[str, Any]] = [
            dict(
                zip(
                    AUDIT_COLUMNS,
                    (
                        role,
                        index,
                        name,
                        count,
                        decision.status,
                        decision.rule,
                        decision.reason,
                    ),
                    strict=True,
                )
            )
            for index, (name, count, decision) in enumerate(
                zip(names, counts, decisions, strict=True)
            )
        ]
        audit.extend(role_audit)
        status_counts = Counter(row["status"] for row in role_audit)
        excluded_count = sum(
            row["count"] for row in role_audit if row["status"] == "exclude"
        )
        personal_excluded_count = sum(
            row["count"]
            for row in role_audit
            if row["status"] == "exclude" and row["rule"] != "aggregate_label"
        )
        tables_summary[role] = {
            "source_file": original,
            "source_sha256": _sha256(source_bytes),
            "source_rows": table.num_rows,
            "source_count": sum(counts),
            "cleaned_file": cleaned,
            "cleaned_sha256": _sha256(cleaned_bytes),
            "cleaned_rows": cleaned_table.num_rows,
            "cleaned_count": sum(cleaned_table["count"].to_pylist()),
            "excluded_rows": status_counts["exclude"],
            "review_rows": status_counts["review"],
            "kept_without_review_rows": status_counts["keep"],
            "excluded_count_including_aggregate": excluded_count,
            "excluded_count_without_aggregate": personal_excluded_count,
        }
    outputs[(AUDIT_PATH / "name_audit.parquet").as_posix()] = _parquet_bytes(
        pa.Table.from_pylist(audit, schema=AUDIT_SCHEMA)
    )
    outputs[(AUDIT_PATH / "exclusions.csv").as_posix()] = _csv_bytes(
        [row for row in audit if row["status"] == "exclude"]
    )
    outputs[(AUDIT_PATH / "review.csv").as_posix()] = _csv_bytes(
        [row for row in audit if row["status"] == "review"]
    )
    summary = {
        "policy_revision": policy["policy_revision"],
        "policy_sha256": _sha256(policy_bytes),
        "audited_rows": len(audit),
        "tables": tables_summary,
        "limitations": "Every row was screened by the declared policy; retained entries are not independently verified. Review entries remain sampleable.",
    }
    outputs[(AUDIT_PATH / "summary.json").as_posix()] = _json_bytes(summary)
    outputs[(DATA_PATH / MANIFEST_ARTIFACT).as_posix()] = _json_bytes(
        {
            "schema_version": 1,
            **summary,
            "build": {
                "pyarrow_version": pa.__version__,
                "parquet_version": "2.6",
                "compression": "zstd",
                "row_group_size": 65536,
            },
            "derived_sha256": {
                path: _sha256(raw) for path, raw in sorted(outputs.items())
            },
        }
    )
    return outputs


def check_outputs(root: Path, outputs: dict[str, bytes]) -> list[str]:
    """Return missing/stale derived files without modifying anything."""
    return [
        path
        for path, raw in outputs.items()
        if not (root / path).is_file() or (root / path).read_bytes() != raw
    ]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check", action="store_true", help="Verify derived files without writing"
    )
    args = parser.parse_args()
    outputs = build_outputs(
        REPO_ROOT / DATA_PATH, (REPO_ROOT / DATA_PATH / POLICY_ARTIFACT).read_bytes()
    )
    if args.check:
        stale = check_outputs(REPO_ROOT, outputs)
        if stale:
            parser.exit(
                1, "Missing or stale cleanup outputs:\n" + "\n".join(stale) + "\n"
            )
    else:
        for path, raw in outputs.items():
            target = REPO_ROOT / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(raw)
    summary = json.loads(outputs[(AUDIT_PATH / "summary.json").as_posix()])
    print(
        f"{'Verified' if args.check else 'Built'} cleanup for {summary['audited_rows']:,} source rows."
    )
    for role, table in summary["tables"].items():
        print(
            f"{role}: {table['cleaned_rows']:,} retained; {table['excluded_rows']} excluded; {table['review_rows']} retained for review."
        )


if __name__ == "__main__":
    main()
