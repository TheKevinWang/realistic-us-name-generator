# Changelog

## Unreleased

- Replace account CSV files only after a complete export is ready.
- Rebuild cleaned Census tables with Python development dependencies before
  compiling the native extension. Reject policies that retain the first-name
  aggregate row.
- Clarify the Census race and Hispanic-origin filter definitions.
- Accept a single string as one username template, validate oversized counts
  as argument errors, and share provenance strings within each Python batch.

## 0.4.0 (2026-10-16)

- Replace Python's independent name sampler with PyO3 bindings to the existing
  Rust engine. Both languages now share embedded data loading, weighted
  sampling, casing, and the ChaCha12 random stream. Python seeded output
  changes; equal Rust and Python seeds now produce equal records.
- Build the mixed Python/Rust package with Maturin and stable-ABI CPython
  wheels for Python 3.11 and later. Source builds require Rust 1.88 or later
  and a native toolchain. Rust consumers keep Python bindings optional.
- Preserve the Python API, immutable dataclass records, public exception
  imports, CLI, username templates, and `scripts/make_accounts.py`. Release
  the Python interpreter lock during Rust table initialization and sampling.
- Move NumPy and PyArrow to development dependencies for offline cleanup and
  audit tools; runtime name and account generation need neither library.

## 0.3.0 (2026-10-11)

- Add a native Rust Cargo library with `generate_names`, reusable
  `NameGenerator`, typed demographic constraints, and 128-bit seeds. Embed
  the cleaned Census tables, cache preparation and conditional distributions
  across threads, and preserve the shared sampling weights and data revision.
  Rust uses its own versioned ChaCha12 stream; Python seeded output is unchanged.
- Add a runnable Rust example, source-derived distribution tests across all
  21 constraint combinations, seeded fixtures, and local dependency examples.

- Generation now uses cleaned copies of the complete Census 2020 tables:
  53,610 first names and 156,617 surnames. Exclude the five generic first-name
  entries BABY, BOY, GIRL, MALE, and FEMALE and the two surname entries
  ANONYMOUS and TEST by an explicit demo-output policy. The aggregate
  ALL OTHER NAMES row is also absent from the cleaned data.
- Preserve the original Census artifacts byte-for-byte and all retained
  spellings, counts, demographic cells, and relative row order. Ambiguous
  ordinary-word surnames, short names, and first/surname overlaps remain.
- Add a declarative curation policy, full 210,235-row audit, exclusion reasons,
  38-entry review list, source/output digests, and a reproducible build/check
  command: `python scripts/clean_name_data.py [--check]`.
- Seeded names and `data_revision` change with the cleaned artifacts. Replay
  of previous versions requires their original package and data revision.
  Retained names are source-recorded, not independently verified personal names.

## 0.2.0 (2026-09-16)

- Username template engine: usernames can be built from small text templates
  mixing literal text with `{first}`, `{last}`, `{fi}`, `{li}`, `{num:N}`,
  `{year}`, and `{choice:a,b}` placeholders, with `lower`, `upper`, `alnum`,
  and `truncate:N` transforms (`{{` escapes a literal brace).
- New public `render_username` and `render_usernames` functions
  (`realistic_us_name_generator.usernames`). Username rendering defaults to
  `random.SystemRandom()` and is reproducible only with an explicit
  `rng=random.Random(seed)`; rendering from a seeded rng is locked by a frozen
  fixture, and the rng consumption order (template choice, then token draws
  left to right, then redraws) is versioned behavior.
- `scripts/make_accounts.py` gains `--template` (repeatable, default
  `{first|lower|alnum}.{last|lower|alnum}.{num:4}`), `--username-seed`,
  `--max-length`, `--username-regex`, and `--dedupe`. The numeric username
  suffix changed from the unpadded 1000-99999 draw to a zero-padded `num:4`
  draw. Constraint failures exit with status 2 and write no rows.

## 0.1.0 (2026-08-22)

Initial release.

- Population-weighted first-and-last name generation sampled from the 2020
  Census frequently occurring name tables via the `generate_names` library API
  and the `realistic-us-names generate` command.
- Optional `race_ethnicity` and `sex` sampling-strata constraints; `seed`
  reproducibility; attestation of every generated name part against the
  packaged tables.
- Provenance metadata on every record: `reference_population` and a
  `data_revision` derived from the exact packaged artifacts and their schema
  versions.
- Strict schema and value validation of the packaged Parquet assets with the
  `ALL OTHER NAMES` aggregate first-name row retained for provenance but
  excluded from sampling (53,615-name sampleable universe).
- Deterministic display casing for output names.

Note: seeded output is versioned behavior. Ordering, weights, the PRNG
(ChaCha12 starting with 0.4.0; earlier Python versions used
`numpy.random.PCG64`), random-number consumption, display casing, and the data
artifacts are all part of the reproducibility contract. A deliberate change to
any of these requires a package-version change; changing the artifact bytes
also changes `data_revision`.
