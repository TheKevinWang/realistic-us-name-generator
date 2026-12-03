# Original and cleaned Census 2020 frequently occurring name tables

The original Parquet files below are byte-identical copies from the
[ethnicolr repository](https://github.com/appeler/ethnicolr/tree/675b622/ethnicolr/data/census).
They contain aggregate counts and percentages from the
[2020 U.S. Census name tables](https://www.census.gov/topics/population/genealogy/data/2020_names.html).
Runtime generation uses the cleaned copies.
Generation never imports `ethnicolr`, runs a model, or uses the network.

- `census_2020_first_names.parquet`
  - Upstream: `ethnicolr/ethnicolr/data/census/census_2020_first_names.parquet`
  - SHA-256: `855bd167a4268d8a086920dbae2312d3c7bf6ef56515825621cdcfb38d5d51ba`
  - 53,616 original rows, including 53,615 individual entries
  - Contains the aggregate row `ALL OTHER NAMES` (count 18,794,703), retained
    for provenance but excluded from generation
- `census_2020.parquet`
  - Upstream: `ethnicolr/ethnicolr/data/census/census_2020.parquet`
  - SHA-256: `3cf460768b310aa39dc86eb8eeb609792f496c2ecb54fb559999255b980575bd`
  - 156,619 rows

Both artifacts carry schema version `1` under the `ethnicolr.schema_version`
metadata key. Source year is 2020. Names below the Census publication threshold
are absent. Published cells include disclosure-avoidance noise. First-name
race/Hispanic-origin and sex percentages are separate marginals published
without their joint distribution.

## Cleaned runtime artifacts

- `census_2020_first_names_cleaned.parquet`
  - SHA-256: `31fff2089c39772dc0256c43b6b158b942f39b74eb60458ef2ca2f77b5dd46e6`
  - 53,610 rows, count 283,137,277
  - Excludes `ALL OTHER NAMES`, `BABY`, `BOY`, `GIRL`, `MALE`, and `FEMALE`
- `census_2020_cleaned.parquet`
  - SHA-256: `0c472de9be56d1c7c935eaef8b4684e9bc6d94e46b5e1ba5105c1d8671c325fd`
  - 156,617 rows, count 262,610,385
  - Excludes `ANONYMOUS` and `TEST` as explicit demo-output policy choices;
    these spellings are not asserted to be impossible real surnames

Schemas, retained values, and retained relative order match the originals.
Source ranks and cumulative proportions are preserved for provenance; runtime
probabilities are recomputed from retained counts and demographic shares.
The Rust engine embeds the two cleaned files and uses them for both Rust and
Python generation. These files produce data revision
`sha256:b4eea1b231882ce356bf9a896a46bef097388197e543c5be66f52cee3effca26`.

`curation_policy.json` specifies role-specific decisions and retained review
terms. `curation_manifest.json` records the exact policy, original, cleaned,
and audit digests, counts, and writer settings. The original data remains
immutable; ambiguity and source membership do not establish personal-name
validity. For example, `MALE` is removed as a first name but retained as a
surname, and `MALEK`, `MALENA`, and `EMMALEE` are untouched.

See the [cleanup audit](../../../../docs/data_quality/README.md) for commands to
rebuild or verify the cleaned artifacts.
The complete 210,235-row audit is `docs/data_quality/name_audit.parquet`;
`exclusions.csv` records eight exclusions including the aggregate; `review.csv`
lists 38 retained ambiguous entries; `summary.json` records affected counts.
