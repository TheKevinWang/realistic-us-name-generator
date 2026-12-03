# Complete-source cleanup audit

The generator uses the cleaned tables produced by
`python scripts/clean_name_data.py`. Both original Census 2020 tables remain
unchanged. All 210,235 original rows are screened by the packaged
`src/realistic_us_name_generator/data/census/curation_policy.json`.

`name_audit.parquet` contains one record per source row: role, zero-based source
index, original name and count, decision, rule, and reason. A **keep** decision
means no conservative rule matched. An **exclude** decision removes the row
from the cleaned copy. A **review** decision retains the row while documenting
ambiguity. These decisions record the cleanup policy for each source entry.

`exclusions.csv` records the five generic first-name exclusions, the two
explicit surname placeholder exclusions, and the first-name aggregate row.
`review.csv` lists the 38 retained ambiguous entries. `summary.json` records
counts, source and cleaned digests, and limitations. The packaged
`curation_manifest.json` also records hashes of every generated audit file.

The surname exclusions ANONYMOUS and TEST are demo-output choices and can also
be real names. Other ambiguous surnames, including PERSON, CHILD, DOE, MALE,
and HOUSEHOLDER, remain. Short names, rare spellings, ordinary words,
first/surname overlaps, and substrings such as MALE inside MALEK are preserved.
The Census explains the ambiguity and surviving generic entries in its
[2020 first-name methodology](https://www2.census.gov/library/publications/decennial/2020/c2020br-13.pdf).

To inspect a particular entry with the existing environment:

```python
import pyarrow.parquet as pq
import pyarrow.compute as pc

audit = pq.read_table("docs/data_quality/name_audit.parquet")
print(audit.filter(pc.equal(audit["name"], "MALE")).to_pylist())
```

From the repository root, run these commands to rebuild or verify the cleaned
tables and audit files. They work before the native extension is built.

```sh
uv run --isolated --locked --only-group dev python scripts/clean_name_data.py
uv run --isolated --locked --only-group dev python scripts/clean_name_data.py --check
```

Use the locked PyArrow version and the writer settings recorded in the curation
manifest for byte-identical results.
