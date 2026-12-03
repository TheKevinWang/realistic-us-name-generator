"""Generate an account CSV of usernames, passwords, and full names.

Each row is ``<username>,<password>,<Full Name>``. Usernames are rendered
from one or more username templates (see ``--template``); they are
reproducible only when ``--username-seed`` is given. Names are reproducible
only when ``--seed`` is given. Passwords come from Python's ``secrets``
module and are never reproducible from any seed.

Run in a fresh process from the project root:

    uv run python scripts/make_accounts.py --count 20 --seed 2020 > accounts.csv

    uv run python scripts/make_accounts.py --count 5 --seed 2020 --username-seed 7 --template "{fi|lower}{last|lower}{num:3}"
"""

from __future__ import annotations

import argparse
import csv
import random
import secrets
import string
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import IO

from realistic_us_name_generator import generate_names, render_usernames

_DEFAULT_TEMPLATE = "{first|lower|alnum}.{last|lower|alnum}.{num:4}"


def _password(length: int) -> str:
    lower = string.ascii_lowercase
    upper = string.ascii_uppercase
    digits = string.digits
    special = "!@#$%^&*"
    alphabet = lower + upper + digits + special
    chars = [
        secrets.choice(lower),
        secrets.choice(upper),
        secrets.choice(digits),
        secrets.choice(special),
    ]
    chars += [secrets.choice(alphabet) for _ in range(length - len(chars))]
    secrets.SystemRandom().shuffle(chars)
    return "".join(chars)


def _rows(args: argparse.Namespace) -> list[list[str]]:
    records = generate_names(
        count=args.count,
        race_ethnicity=args.race_ethnicity,
        sex=args.sex,
        seed=args.seed,
    )
    usernames = render_usernames(
        records,
        args.template,
        rng=None if args.username_seed is None else random.Random(args.username_seed),
        max_length=args.max_length,
        pattern=args.username_regex,
        unique=args.dedupe,
    )
    return [
        [username, _password(args.password_length), record.full_name]
        for username, record in zip(usernames, records, strict=True)
    ]


def write_accounts(out: IO[str], args: argparse.Namespace) -> None:
    rows = _rows(args)  # rendered before any row is written: no partial output
    writer = csv.writer(out, lineterminator="\n")
    for row in rows:
        writer.writerow(row)


def _replace_accounts(path: Path, args: argparse.Namespace) -> None:
    out = NamedTemporaryFile(
        mode="w", encoding="utf-8", newline="", dir=path.parent, delete=False
    )
    temporary_path = Path(out.name)
    try:
        with out:
            write_accounts(out.file, args)
        temporary_path.replace(path)
    finally:
        temporary_path.unlink(missing_ok=True)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Generate an account CSV of usernames, passwords, and full names."
    )
    parser.add_argument("--count", type=int, default=1)
    parser.add_argument("--race-ethnicity", default=None)
    parser.add_argument("--sex", default=None)
    parser.add_argument("--seed", type=int, default=None)
    parser.add_argument("--password-length", type=int, default=16)
    parser.add_argument(
        "--template",
        action="append",
        metavar="TEMPLATE",
        default=None,
        help=(
            "Username template, repeatable; rows randomly mix the given shapes. "
            "Tokens: first, last, fi, li, num:N, year, choice:a,b; transforms: "
            "lower, upper, alnum, truncate:N (default: %(default)s)"
        ),
    )
    parser.add_argument(
        "--username-seed",
        type=int,
        default=None,
        help=(
            "Seed for username rendering; when omitted, usernames are "
            "cryptographically random and never reproducible"
        ),
    )
    parser.add_argument("--max-length", type=int, default=None)
    parser.add_argument(
        "--username-regex",
        default=None,
        help="Regular expression each username must fully match",
    )
    parser.add_argument(
        "--dedupe",
        action="store_true",
        help="Keep every username distinct",
    )
    parser.add_argument("--output", help="Output CSV path (default: stdout)")
    args = parser.parse_args()

    if args.count < 1:
        parser.error("--count must be a positive integer")
    if args.password_length < 4:
        parser.error("--password-length must be at least 4")
    if args.max_length is not None and args.max_length < 1:
        parser.error("--max-length must be a positive integer")
    if args.template is None:
        args.template = [_DEFAULT_TEMPLATE]

    try:
        if args.output:
            _replace_accounts(Path(args.output), args)
        else:
            write_accounts(sys.stdout, args)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(2) from None


if __name__ == "__main__":
    main()
