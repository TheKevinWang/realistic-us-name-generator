# Usage

## Python

Use CPython 3.11 or later. In a repository checkout, run `uv sync --locked`
and use `uv run` to invoke Python or the CLI. Source builds require Rust
1.88 or later and a native toolchain such as MSVC Build Tools on Windows. A
prebuilt wheel for your platform can be installed with `python -m pip install`
followed by the wheel path. Wheels run without Rust, NumPy, or PyArrow installed.

```python
from realistic_us_name_generator import generate_names

names = generate_names(count=3, race_ethnicity="hispanic", sex="female", seed=2020)
for name in names:
    print(name.full_name)
```

`generate_names(count=1, *, race_ethnicity=None, sex=None, seed=None)` returns
a list of immutable `GeneratedName` records. `count` is a positive integer
within the platform's Rust `usize` range. `seed` is an integer from 0 through
`2**128 - 1` or `None` for fresh randomness. Both integer arguments exclude
booleans. The [Census category table](../SPEC.md#52-supported-racehispanic-origin-categories)
lists the exact lowercase values for `race_ethnicity`. The first-name table
provides the `sex` values `male` and `female`. Each optional constraint can
be used independently.

## Rust

Use Rust 1.88 or later. Add a dependency pointing to your checkout.

```toml
[dependencies]
realistic-us-name-generator = { path = "../realistic_us_name_generator" }
```

```rust
use realistic_us_name_generator::{generate_names, GenerateOptions, RaceEthnicity, Sex};

fn main() -> Result<(), realistic_us_name_generator::Error> {
    let names = generate_names(3, GenerateOptions {
        race_ethnicity: Some(RaceEthnicity::Hispanic),
        sex: Some(Sex::Female),
        seed: Some(2020),
    })?;
    for name in names {
        println!("{}", name.full_name);
    }
    Ok(())
}
```

`GenerateOptions::default()` leaves both constraints unset and uses fresh
randomness. `generate_names` starts a new stream on every call and accepts a
positive `usize` count. To keep one stream across calls, construct a
`NameGenerator` and call `generate()` or `generate_many(count)`. Independent
generators share prepared tables and can run on separate threads.

Run `cargo run --example generate` or browse the Rust API locally with
`cargo doc --no-deps --open`.

## Record fields

Rust and Python expose the same fields. Rust uses typed enums for
`race_ethnicity` and `sex` that parse and display the same lowercase values
used by Python and the CLI.

| Field | Meaning |
| --- | --- |
| `first_name` | Display-cased first name |
| `last_name` | Display-cased surname |
| `full_name` | `first_name + " " + last_name` |
| `race_ethnicity` | Census race/Hispanic-origin stratum shared by the first name and surname |
| `sex` | Census sex stratum used for the first name |
| `reference_population` | `U.S. Census 2020 frequently occurring name tables` |
| `data_revision` | `sha256:` identifier derived from the embedded tables and their schema versions |

For seeded replay, keep the package version, data revision, seed, and arguments
fixed. The [specification](../SPEC.md#64-randomness-and-reproducibility) describes
the shared random stream and the Census data limits.

## Command line

```sh
realistic-us-names generate --count 3 --race-ethnicity hispanic --sex female --seed 2020
realistic-us-names generate --count 3 --seed 2020 --format csv
```

Use `uv run` before either command when working from a checkout. The CLI
defaults to one record and JSON Lines, with one JSON object per line. CSV uses
the same fields and includes a header. Run `realistic-us-names generate --help`
for all options and category values. The CLI writes data to stdout and
diagnostics to stderr. Invalid arguments or unsupported constraints exit with
status 2, and data-integrity errors exit with status 1. Both failures produce
empty stdout.

## Look up a name's Census frequency

Read the bundled Census tables directly for a published count, rank, or
percentage. The generator's public API and CLI sample names. From the
repository root, run the following in Python with PyArrow installed.

```python
from pathlib import Path

import pyarrow.parquet as pq

data_dir = Path("src/realistic_us_name_generator/data/census")
name = "Smith".strip().upper()
rows = pq.read_table(
    data_dir / "census_2020.parquet",
    columns=["rank", "count", "prop100k"],
    filters=[("name", "=", name)],
).to_pylist()

if rows:
    row = rows[0]
    percentage = row["prop100k"] / 1000
    print(f'{name} ranks #{row["rank"]} with {row["count"]:,} occurrences ({percentage:.3f}%).')
else:
    print(f"No published surname entry for {name}.")
```

`SMITH` ranks first with 2,369,644 occurrences, about 0.793% in the 2020
Census surname table. `prop100k` gives occurrences per 100,000. Divide by
1,000 to express it as a percentage.

Use `census_2020_first_names.parquet` for first-name frequencies. Its
`ALL OTHER NAMES` row combines unpublished first names. If a spelling is
absent, the table has no published count for it. The two tables report
first-name and surname frequencies separately, so they cannot establish the
frequency of a full name.

## Account CSVs

Run the account script from the checkout.

```sh
uv run python scripts/make_accounts.py --count 3 --seed 2020 --username-seed 7 --output accounts.csv
```

Each row contains a username, password, and full name. The CSV has no header.
With no `--output`, the script writes to stdout. When given a path, the script
replaces the file after the full export succeeds. Passwords default to 16
characters and use Python's `secrets` module regardless of either seed.
Use `--password-length` to set a length of at least 4.

### Username templates

The default account username template is
`{first|lower|alnum}.{last|lower|alnum}.{num:4}`. Repeat `--template` to supply
multiple templates. For a username that looks like `jsmith42`, use
`--template "{fi|lower}{last|lower|alnum}{num:2}"`.

| Placeholder | Output |
| --- | --- |
| `{first}`, `{last}` | First name or surname as displayed |
| `{fi}`, `{li}` | First character of the first name or surname |
| `{num:N}` | Uniform integer from 0 through `10**N - 1`, zero-padded to `N` digits (1–9) |
| `{year}` | Integer part of a triangular draw with low 1955, high 2006, and mode 1995 |
| `{choice:a,b,c}` | Uniform choice between comma-separated options, including empty options |

Choice options can contain literal text other than braces and `|`.
Transforms apply from left to right inside a placeholder. `lower` and `upper`
change case, `alnum` keeps Unicode alphanumeric characters, and `truncate:N`
keeps at most the first `N` characters (1–64). Text outside placeholders is
literal. Use `{{` for a literal opening brace. A closing brace outside a
placeholder is literal as written.

Python callers can import `render_username(record, template, *, rng=None)`
or `render_usernames(records, templates, *, rng=None, max_length=None,
pattern=None, unique=False)` from the package. The batch function accepts
one template string or a sequence of strings. It tries up to 100 renderings
per record to satisfy the supplied constraints on length, `re.fullmatch`,
and batch uniqueness. Set `max_length` to a positive integer. Exhaustion
raises `ValueError`. The account script exposes these constraints as
`--max-length`, `--username-regex`, and `--dedupe`.

The default renderer uses `random.SystemRandom()`. Pass
`rng=random.Random(seed)` for repeatable username draws, or use
`--username-seed` in the account script. The batch renderer consumes randomness
in template-choice order, then token order from left to right, repeating that
sequence for each attempt.
