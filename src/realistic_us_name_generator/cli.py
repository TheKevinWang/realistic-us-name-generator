"""Command-line interface for the realistic US name generator."""

from __future__ import annotations

import argparse
import csv
import dataclasses
import io
import json
import sys
from typing import NoReturn

from ._constants import RACE_ETHNICITY_CATEGORIES, SEX_CATEGORIES
from .errors import DataIntegrityError
from .generator import generate_names
from .models import GeneratedName

_FIELD_NAMES = tuple(field.name for field in dataclasses.fields(GeneratedName))
_DISCLAIMER = (
    "Race/Hispanic-origin and sex values are source sampling strata, "
    "not facts about a person."
)


class _ArgumentError(Exception):
    pass


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        raise _ArgumentError(message)


def build_parser() -> argparse.ArgumentParser:
    parser = _Parser(
        prog="realistic-us-names",
        description=_DISCLAIMER,
    )
    subparsers = parser.add_subparsers(dest="command", required=True, metavar="command")
    generate = subparsers.add_parser(
        "generate",
        description=(
            "Generate population-weighted US name records sampled from the 2020 "
            "Census frequently occurring name tables. " + _DISCLAIMER
        ),
        help="generate name records",
    )
    generate.add_argument(
        "--count",
        type=int,
        default=1,
        metavar="INTEGER",
        help="number of records to generate (default: 1)",
    )
    generate.add_argument(
        "--race-ethnicity",
        choices=RACE_ETHNICITY_CATEGORIES,
        help="constrain sampling to one race/Hispanic-origin stratum",
    )
    generate.add_argument(
        "--sex",
        choices=SEX_CATEGORIES,
        metavar="male|female",
        help="constrain sampling to a male or female stratum",
    )
    generate.add_argument(
        "--seed",
        type=int,
        default=None,
        metavar="INTEGER",
        help="seed for reproducible output (default: nondeterministic)",
    )
    generate.add_argument(
        "--format",
        choices=("jsonl", "csv"),
        default="jsonl",
        help="output format (default: jsonl)",
    )
    return parser


def _serialize_jsonl(records: list[GeneratedName]) -> str:
    out = io.StringIO()
    for record in records:
        out.write(json.dumps({name: getattr(record, name) for name in _FIELD_NAMES}))
        out.write("\n")
    return out.getvalue()


def _serialize_csv(records: list[GeneratedName]) -> str:
    out = io.StringIO(newline="")
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(_FIELD_NAMES)
    for record in records:
        writer.writerow([getattr(record, name) for name in _FIELD_NAMES])
    return out.getvalue()


def _serialize(records: list[GeneratedName], fmt: str) -> str:
    if fmt == "csv":
        return _serialize_csv(records)
    return _serialize_jsonl(records)


def _write_stdout(text: str) -> None:
    stream = sys.stdout
    reconfigure = getattr(stream, "reconfigure", None)
    if reconfigure is not None:
        try:
            reconfigure(encoding="utf-8", newline="")
        except (ValueError, OSError):  # pragma: no cover - environment dependent
            pass
    stream.write(text)


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except _ArgumentError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.command != "generate":
        print(f"error: unknown command {args.command!r}", file=sys.stderr)
        return 2

    try:
        records = generate_names(
            count=args.count,
            race_ethnicity=args.race_ethnicity,
            sex=args.sex,
            seed=args.seed,
        )
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except DataIntegrityError as exc:
        print(f"data error: {exc}", file=sys.stderr)
        return 1

    try:
        text = _serialize(records, args.format)
    except DataIntegrityError as exc:  # pragma: no cover - serialization cannot fail
        print(f"data error: {exc}", file=sys.stderr)
        return 1

    _write_stdout(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
