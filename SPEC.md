# Realistic US Name Generator Specification

This specification defines name generation and its public interfaces. See the
[usage guide](docs/usage.md) for examples and account CSV generation.

## 1. Purpose

The Realistic US Name Generator produces population-weighted first-and-last
name combinations using published United States Census name data. Generated
names are intended for software testing, demonstrations, fixtures, and other
uses that need plausible aggregate US naming patterns without copying a list
of real people.

The generator samples only **attested names**. It does not invent spellings,
complete partial names, or use a language model to create plausible-looking
names. Every generated first name and surname must be traceable to a declared
source table.

The generator may be conditioned on the race/Hispanic-origin and sex
categories available in the source data. These categories are sampling strata,
not claims about the identity of a real person.

## 2. Goals

1. Generate first-and-last name combinations from the 2020 Census tables.
2. Weight common names more heavily than uncommon names according to their
   published counts.
3. Preserve broad race/Hispanic-origin associations by sampling both parts of
   a full name through one shared category.
4. Support optional race/Hispanic-origin and sex constraints.
5. Produce repeatable results when given the same seed, software version, data
   revision, and arguments.
6. Expose enough provenance to audit how a result was generated.
7. Be importable as a native Rust library and a Python library, with a Python
   command-line program.

## 3. Non-goals

The following are outside the scope of name generation.

- generate unattested or novel names;
- infer the identity, race, ethnicity, sex, nationality, or ancestry of a real
  person;
- model middle names, initials, honorifics, suffixes, nicknames, compound
  households, or family relationships;
- model age, birth cohort, state, region, language, religion, immigration
  history, or correlations finer than the published categories;
- reproduce real first-name/surname pairings;
- promise that a generated full name does not belong to a real person;
- use the neural models included in `ethnicolr` for name generation; or
- describe a timeless or perfectly current US population.

## 4. Terminology

**Attested name**<br>
A normalized name spelling appearing in the declared source table. Census
tables use uppercase spelling, so attestation does not guarantee that display
capitalization is historically or personally exact.

**Reference population**<br>
The population enumerated by the 2020 United States Census and represented by
the published frequently occurring name tables. This is narrower than “all
people currently living in the United States.”

**Race/Hispanic-origin category**<br>
One of the mutually exclusive categories published with the name tables. This
specification uses it as a latent sampling stratum and exposes it as
`race_ethnicity` in the API for brevity.

**Sex category**<br>
The `male` or `female` category published with the 2020 first-name table. The
source does not provide gender identity, nonbinary categories, or the joint
distribution of sex and race/Hispanic origin.

**Data revision**<br>
A stable identifier derived from the exact first-name and surname artifacts
used by a run.

## 5. Source data

### 5.1 Required artifacts

The original schema-versioned Parquet files are retained for provenance:

- `src/realistic_us_name_generator/data/census/census_2020_first_names.parquet`
- `src/realistic_us_name_generator/data/census/census_2020.parquet`

The first-name table contains 53,616 rows and includes name count,
race/Hispanic-origin percentages, and male/female percentages. The cleanup
excludes the aggregate row `ALL OTHER NAMES` (count 18,794,703), which covers
unpublished spellings. The surname table contains 156,619 rows with name
counts and race/Hispanic-origin percentages. The [data provenance notes](src/realistic_us_name_generator/data/census/README.md)
record the upstream paths and checksums.

Runtime sampling uses the two cleaned tables
`src/realistic_us_name_generator/data/census/census_2020_first_names_cleaned.parquet`
and `src/realistic_us_name_generator/data/census/census_2020_cleaned.parquet`.
These retain 53,610 first names and 156,617 surnames with original spellings,
counts, demographic values, schemas, and relative order. The original packaged
artifacts remain byte-identical. `scripts/clean_name_data.py` applies the
packaged `curation_policy.json`, audits all 210,235 original rows, and writes
an exclusion log, retained-review CSV, complete Parquet ledger, and digest
manifest. Its `--check` option verifies all generated files without writing.

The cleanup excludes the aggregate label; generic first-name entries BABY,
BOY, GIRL, MALE, and FEMALE; and surname ANONYMOUS and TEST as explicit
demo-output policy choices. The latter choices do not claim those spellings
cannot be real surnames. Ambiguous review entries remain sampleable. Rarity,
short length, first/surname overlap, ordinary-word status, and generic-word
substrings never cause automatic exclusion. Source attestation does not
constitute independent verification that every retained entry is a personal
name. Sampling probabilities are normalized over the cleaned population.

The runtime must validate the table schema and schema-version metadata before
sampling. Missing columns, nonnumeric weights, duplicate normalized names,
negative counts, or a nonpositive total distribution are data-integrity
errors; the generator must not silently repair or ignore them.

### 5.2 Supported race/Hispanic-origin categories

The public values and their source columns are:

| Public value | Source column | Meaning in the source |
| --- | --- | --- |
| `white` | `pctwhite` | Non-Hispanic White alone |
| `black` | `pctblack` | Non-Hispanic Black or African American alone |
| `aian` | `pctaian` | Non-Hispanic American Indian and Alaska Native alone |
| `api` | `pctapi` | Non-Hispanic Asian alone or non-Hispanic Native Hawaiian and Other Pacific Islander alone (combined) |
| `two_or_more_races` | `pct2prace` | Non-Hispanic Two or More Races |
| `hispanic` | `pcthispanic` | Hispanic or Latino origin, any race |

Public category names must remain stable within a major software version.
Source terminology must be preserved in documentation even if a future
release adds friendlier aliases.

### 5.3 Data limitations

- The tables omit names below the Census publication threshold, so the
  generator represents the covered population rather than every observed
  spelling.
- Published cells include disclosure-avoidance noise. Very small percentages
  must not be presented as exact measurements.
- Race/Hispanic-origin percentages and sex percentages are separate marginals;
  their joint distribution for a name is not published.
- First-name and surname tables do not reveal actual full-name pairings.
- The tables contain normalized uppercase spellings and cannot reliably
  reconstruct personal capitalization such as every `Mc`, `Mac`, or name
  particle convention.

These limitations must be visible in user-facing documentation and must not be
hidden behind language such as “demographically accurate person.”

## 6. Sampling model

### 6.1 Weight preparation

For each first name \(f\), let:

- \(N_f\) be its published count;
- \(R_{f,c}\) be its published percentage for race/Hispanic-origin category
  \(c\), divided by 100; and
- \(S_{f,s}\) be its published percentage for sex category \(s\), divided by
  100.

For each surname \(l\), let \(N_l\) be its count and \(R_{l,c}\) its category
share.

Before use, each row's finite, nonnegative category shares must be normalized
to sum to one. This normalization corrects only rounding or
disclosure-avoidance drift; it must not add a category absent from the source.
The male/female shares are normalized in the same way.

The operational reference-population prior is derived from the covered
first-name table:

\[
P(c) = \frac{\sum_f N_f R_{f,c}}{\sum_f N_f}.
\]

This choice makes the generator's unconditional first-name and category
distributions internally consistent and gives the prior a reproducible,
versioned source.

### 6.2 Unconstrained generation

For each output record, the generator must:

1. Sample a first name with weight \(N_f\).
2. Sample a race/Hispanic-origin category from the selected first name's
   normalized \(R_{f,*}\) distribution.
3. Sample a sex category from the selected first name's normalized
   \(S_{f,*}\) distribution.
4. Sample a surname with weight \(N_l R_{l,c}\), using the category selected in
   step 2.

This process preserves the observed first-name marginal while making the
first name and surname conditionally coherent at the available category
level. It intentionally assumes that first and last names are independent
given the sampled category. No stronger relationship may be claimed.

### 6.3 Conditioned generation

If `race_ethnicity=c` is supplied, the category is fixed and first names are
sampled with weight:

\[
w_f = N_f R_{f,c}.
\]

If `sex=s` is supplied without `race_ethnicity`, first names are sampled with
weight:

\[
w_f = N_f S_{f,s},
\]

after which a category is sampled from \(R_{f,*}\).

If both constraints are supplied, first names are sampled with weight:

\[
w_f = N_f R_{f,c} S_{f,s}.
\]

The last formula is an explicit approximation that treats sex and
race/Hispanic origin as conditionally independent given a first name because
their joint counts are unavailable. In all modes, sample any unspecified
category or sex from the selected first-name row and record any supplied
constraint directly. Draw the surname with weight \(N_l R_{l,c}\) in the
specified or sampled category.

A first-name constraint with zero total weight produces
`Error::UnsupportedConstraint` in Rust and `UnsupportedConstraintError` in
Python.

### 6.4 Randomness and reproducibility

- Sampling must use a local pseudorandom generator and must not mutate Python's
  or NumPy's process-global random state.
- An integer `seed` initializes the generator. With identical arguments,
  package version, data revision, and seed, output order and values must be
  identical.
- Reproducibility across a different package version or data revision is not
  guaranteed and must not be implied.
- Rust and Python use the same Rust generation engine and versioned ChaCha12
  random stream. Equal seeds and constraints produce equal records across
  languages for the same version and embedded data revision.
- Implementations should build normalized cumulative distributions once and
  use binary search for repeated draws. Cached distributions are immutable.
- Duplicate first names, surnames, and full names are allowed. Sampling is with
  replacement because repeated names are part of the target distribution.

## 7. Name presentation

Internal lookup keys remain the normalized uppercase source values. Public
output uses deterministic display casing:

1. Capitalize the first character after a space, hyphen, or apostrophe, or at
   the start of the name, if it is alphabetic.
2. Lowercase other alphabetic characters.
3. Preserve punctuation and spacing present in the source key.

For example, `MARY` becomes `Mary` and `O'NEAL` becomes `O'Neal`. This rule is
deliberately mechanical; `MCDONALD` may become `Mcdonald` because the source
does not establish an authoritative mixed-case spelling. The normalized
spelling, compared case-insensitively, must always remain attested.

## 8. Library APIs

### 8.1 Native Rust API

The root Cargo crate is named `realistic-us-name-generator`; callers import it
as `realistic_us_name_generator`. It requires Rust 1.88 or later and embeds the
two cleaned Census tables. No Python process, runtime file path, or network
access is required for generation. The Rust API exposes:

```rust
pub struct GenerateOptions {
    pub race_ethnicity: Option<RaceEthnicity>,
    pub sex: Option<Sex>,
    pub seed: Option<u128>,
}

pub fn generate_names(count: usize, options: GenerateOptions)
    -> Result<Vec<GeneratedName>, Error>;

impl NameGenerator {
    pub fn new(options: GenerateOptions) -> Result<Self, Error>;
    pub fn generate(&mut self) -> GeneratedName;
    pub fn generate_many(&mut self, count: usize) -> Result<Vec<GeneratedName>, Error>;
    pub fn data_revision(&self) -> &'static str;
}
```

The default options are unconstrained and use operating-system entropy.
`RaceEthnicity` covers `White`, `Black`, `Aian`, `Api`, `TwoOrMoreRaces`, and
`Hispanic`; `Sex` covers `Male` and `Female`. Both enums parse and display the
exact public lowercase values. `GeneratedName` exposes the same field names
as the Python record, with owned strings for name parts, typed demographic
fields, and shared static strings for provenance. `Error` implements
`std::error::Error` and distinguishes invalid count/category/sex, unsupported
constraints, invalid data, entropy failure, and batch allocation failure.

Count must be positive. Invalid batch count or capacity must fail before
advancing a reusable generator's stream. `generate_names` starts a stream per
call; `NameGenerator` continues its stream across calls and batches. Data and
conditional distributions are cached immutably and shared across threads.

The Rust replay contract uses `rand_chacha` 0.3.1 ChaCha12. Expand the `u128`
seed into a 32-byte seed with 16 little-endian bytes followed by 16 zero bytes.
Each uniform draw consumes one `u64`, shifts right by 11, and divides by
`2**53`. Sample first name, category if unspecified, sex if unspecified, then
surname. Preserve source row order, normalization, and display casing.

### 8.2 Python API

Python uses PyO3 bindings to the Rust core through the private
`realistic_us_name_generator._native` module. Maturin builds a mixed package
containing that compiled extension and ordinary Python helpers. The Cargo
`python` feature enables bindings without adding Python to default Rust
dependencies. Runtime generation must not import NumPy, PyArrow, or the
offline `_data.py` audit utilities. Those libraries remain development
dependencies for curation and independent statistical validation. Python
scripts such as `scripts/make_accounts.py` and the CLI continue to use the
public Python API below.

The package must expose:

```python
generate_names(
    count: int = 1,
    *,
    race_ethnicity: str | None = None,
    sex: str | None = None,
    seed: int | None = None,
) -> list[GeneratedName]
```

`GeneratedName` is an immutable record with:

```python
class GeneratedName:
    first_name: str
    last_name: str
    full_name: str
    race_ethnicity: str
    sex: str
    reference_population: str
    data_revision: str
```

Contract requirements:

- `count` must be an integer greater than zero within the platform's Rust
  `usize` range. Booleans are not valid integers for this argument.
- An explicit `seed` must be an integer in the range `0 <= seed < 2**128`,
  excluding booleans.
- `race_ethnicity` accepts only the six public values in section 5.2.
- `sex` accepts only `male` or `female`.
- String option matching is lowercase and exact; the API does not guess or
  silently map free-form demographic labels.
- `full_name` is exactly `first_name + " " + last_name`.
- All records from one call have the same `reference_population` and
  `data_revision`.
- Invalid arguments raise `ValueError`. Invalid or unusable source assets raise
  `DataIntegrityError`. Unsupported constraints raise
  `UnsupportedConstraintError`, a subclass of `ValueError`.
- A call with `seed=None` uses nondeterministic entropy and returns no implied
  replay guarantee.

Illustrative use:

```python
from realistic_us_name_generator import generate_names

names = generate_names(
    count=3,
    race_ethnicity="hispanic",
    sex="female",
    seed=2020,
)
```

## 9. Command-line interface

The installed command is `realistic-us-names`:

```text
realistic-us-names generate
    [--count INTEGER]
    [--race-ethnicity CATEGORY]
    [--sex male|female]
    [--seed INTEGER]
    [--format jsonl|csv]
```

CLI requirements:

- The default count is 1 and the default format is `jsonl`.
- Data is written to standard output. Diagnostics and warnings are written to
  standard error so output can be piped safely.
- JSON Lines uses the Python record field names unchanged.
- CSV emits one header row followed by one row per generated name.
- Invalid arguments and unsupported constraints return status 2.
  Data-integrity failures return status 1. These errors leave stdout empty.
- `--help` lists all supported category values and includes the sampling-strata
  disclaimer.

## 10. Provenance and versioning

`reference_population` must contain a stable value equivalent to
`U.S. Census 2020 frequently occurring name tables`.

`data_revision` must be derived from:

1. the schema version of each required Parquet artifact; and
2. a cryptographic digest of the exact artifact bytes.

The algorithm version is the package version. Any change that can alter seeded
output—including ordering, weight construction, PRNG choice, or display
casing—requires a package-version change and a changelog entry.

The Rust core embeds the cleaned Parquet tables in the compiled library.
Generation in either language must work independently of the current working
directory and make no network request. Original and cleaned artifacts remain
in the Python package for offline auditing.

## 11. Performance requirements

On a typical developer laptop after data loading:

- generating 1,000 unconstrained records should complete in under one second;
- resident memory attributable to prepared sampling tables should remain under
  250 MB; and
- runtime should grow approximately linearly with the requested record count.

The first call may pay the cost of loading and validating the Parquet assets.
Performance tests should report that cold-start cost separately.

## 12. Verification and acceptance criteria

The implementation is acceptable when all of the following pass.

### 12.1 Data integrity

- Every generated first name exists in the first-name artifact after the same
  normalization used by the generator.
- Every generated surname exists in the surname artifact.
- Prepared distributions contain only finite, nonnegative weights and each
  cumulative distribution ends at one within floating-point tolerance.
- The computed data revision changes if either artifact changes.

### 12.2 Functional behavior

- Calls using all supported individual category and sex constraints return the
  requested labels.
- The same seeded call produces byte-for-byte identical serialized records.
- Calls with different seeds do not produce an identical sequence except by
  ordinary chance.
- Invalid counts, categories, sex values, corrupt data, and zero-support
  constraints fail with the documented error and never return partial output.
- Library sampling leaves process-global random state unchanged.

### 12.3 Statistical behavior

Tests use fixed seeds so failures are reproducible.

- In a large unconstrained sample, empirical race/Hispanic-origin and sex
  proportions must fall within five binomial standard errors plus `0.0001` of
  their prepared target proportions.
- For each conditioned category, the empirical distribution of a set of
  preselected common surnames plus an `other` bucket must have total variation
  distance below `0.01` from its prepared distribution.
- The corresponding test must be applied to common first names for
  unconstrained, category-conditioned, and sex-conditioned generation.
- Statistical fixtures must compute expectations from the versioned source
  tables, not duplicate hand-maintained probabilities in test code.

### 12.4 Documentation

- Public documentation includes a minimal library example and CLI example.
- It states the reference population, source year, category definitions,
  attested-name rule, conditional-independence assumptions, disclosure-noise
  limitation, and non-inference warning.

## 13. Responsible-use requirements

Generated demographic labels describe the generator's sampling path. They
must never be presented as verified facts about a person who happens to share
the generated name.

The project documentation must advise against using generated names or the
underlying probabilities for eligibility, employment, housing, credit,
healthcare, law enforcement, identity matching, or other decisions about real
people. A generated full name can coincidentally match a real person and is not
an anonymization mechanism.

## 14. Deferred extensions

The following require new data, a separate design decision, or both:

- birth-cohort and age-conditioned first names;
- state or regional conditioning;
- nonbinary or gender-identity modeling;
- middle names and suffixes;
- authoritative mixed-case spellings;
- culturally specific first-name/surname dependencies finer than the published
  Census categories; and
- uniqueness without materially distorting the target distribution.

These extensions require their own documented data and modeling choices.
