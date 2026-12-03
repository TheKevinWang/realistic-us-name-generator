# Realistic US Name Generator

Generate population-weighted US first and last names for test fixtures, demos,
and simulations. Both name parts are sampled from the cleaned 2020 U.S. Census
frequently occurring name tables and share a race/Hispanic-origin category. Across large batches, generated names distribution appears natural and not have a disproportionately high number people with mismatched ethnic first and last names, etc.  

The Rust library embeds the data and runs offline. The Python library and
JSON Lines/CSV CLI use the same Rust engine. Optional filters select Census
race/Hispanic-origin and sex categories. A seed makes results repeatable with
the same inputs, version, and data revision. Demographic labels describe the
sampling process only.

The bundled tables also provide published counts, ranks, and percentages for
first names and surnames. See the [frequency lookup example](docs/usage.md#look-up-a-names-census-frequency).


## Quick start

Run these commands from a checkout with Python 3.11+, Rust 1.88+, a native
toolchain, and uv installed.

```sh
uv sync --locked
uv run realistic-us-names generate --count 3 --seed 2020
```

The Python API returns records with name parts and sampling metadata.

```python
from realistic_us_name_generator import generate_names

print(generate_names(seed=2020)[0].full_name)
```

## Documentation

- [Usage](docs/usage.md) covers the Rust and Python APIs, CLI, and account CSVs.
- [Specification](SPEC.md) covers the sampling model, categories, and Census data limitations.
- [Data curation](docs/data_quality/README.md) documents the cleanup policy and audit.
