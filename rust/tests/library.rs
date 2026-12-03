use std::{collections::HashMap, sync::OnceLock};

use bytes::Bytes;
use parquet::{
    file::{reader::FileReader, serialized_reader::SerializedFileReader},
    record::RowAccessor,
};
use realistic_us_name_generator::{
    generate_names, Error, GenerateOptions, NameGenerator, RaceEthnicity, Sex, REFERENCE_POPULATION,
};

const REVISION: &str = "sha256:b4eea1b231882ce356bf9a896a46bef097388197e543c5be66f52cee3effca26";
const FIRST_BYTES: &[u8] = include_bytes!(
    "../../src/realistic_us_name_generator/data/census/census_2020_first_names_cleaned.parquet"
);
const SURNAME_BYTES: &[u8] =
    include_bytes!("../../src/realistic_us_name_generator/data/census/census_2020_cleaned.parquet");
const FIRST_BUCKETS: [&str; 8] = [
    "JAMES", "MARY", "JOHN", "ROBERT", "MICHAEL", "DAVID", "WILLIAM", "JENNIFER",
];
const LAST_BUCKETS: [&str; 8] = [
    "SMITH", "JOHNSON", "WILLIAMS", "JONES", "BROWN", "DAVIS", "MILLER", "GARCIA",
];

struct SourceRow {
    name: String,
    count: f64,
    race: [f64; 6],
    sex: [f64; 2],
}

struct Source {
    first: Vec<SourceRow>,
    last: Vec<SourceRow>,
    first_lookup: HashMap<String, usize>,
    last_lookup: HashMap<String, usize>,
}

fn source() -> &'static Source {
    static SOURCE: OnceLock<Source> = OnceLock::new();
    SOURCE.get_or_init(|| {
        let first = read_source(FIRST_BYTES, true);
        let last = read_source(SURNAME_BYTES, false);
        let first_lookup = first
            .iter()
            .enumerate()
            .map(|(i, row)| (row.name.clone(), i))
            .collect();
        let last_lookup = last
            .iter()
            .enumerate()
            .map(|(i, row)| (row.name.clone(), i))
            .collect();
        Source {
            first,
            last,
            first_lookup,
            last_lookup,
        }
    })
}

// Expected probabilities come from source columns selected by name. No
// production preparation, CDFs, column indices, or PRNG are reused.
fn read_source(bytes: &'static [u8], first: bool) -> Vec<SourceRow> {
    let reader = SerializedFileReader::new(Bytes::from_static(bytes)).unwrap();
    let columns: HashMap<_, _> = reader
        .metadata()
        .file_metadata()
        .schema_descr()
        .columns()
        .iter()
        .enumerate()
        .map(|(i, col)| (col.name().to_owned(), i))
        .collect();
    reader
        .get_row_iter(None)
        .unwrap()
        .map(|row| {
            let row = row.unwrap();
            let mut race = [0.0; 6];
            for (value, name) in race.iter_mut().zip([
                "pctwhite",
                "pctblack",
                "pctaian",
                "pctapi",
                "pct2prace",
                "pcthispanic",
            ]) {
                *value = row.get_double(columns[name]).unwrap();
            }
            let total = race.iter().sum::<f64>();
            race.iter_mut().for_each(|value| *value /= total);
            let mut sex = if first {
                [
                    row.get_double(columns["pctmale"]).unwrap(),
                    row.get_double(columns["pctfemale"]).unwrap(),
                ]
            } else {
                [0.0, 0.0]
            };
            if first {
                let total = sex.iter().sum::<f64>();
                sex.iter_mut().for_each(|value| *value /= total);
            }
            SourceRow {
                name: row.get_string(columns["name"]).unwrap().clone(),
                count: row.get_long(columns["count"]).unwrap() as f64,
                race,
                sex,
            }
        })
        .collect()
}

fn seeded(seed: u128) -> GenerateOptions {
    GenerateOptions {
        seed: Some(seed),
        ..Default::default()
    }
}

#[test]
fn public_api_has_stable_metadata_and_attested_parts() {
    let source = source();
    assert_eq!(source.first.len(), 53_610);
    assert_eq!(source.last.len(), 156_617);
    let generator = NameGenerator::new(seeded(2020)).unwrap();
    assert_eq!(generator.data_revision(), REVISION);
    for name in generate_names(2_000, seeded(42)).unwrap() {
        assert_eq!(
            name.full_name,
            format!("{} {}", name.first_name, name.last_name)
        );
        assert_eq!(name.reference_population, REFERENCE_POPULATION);
        assert_eq!(name.data_revision, REVISION);
        assert!(source
            .first_lookup
            .contains_key(&name.first_name.to_uppercase()));
        assert!(source
            .last_lookup
            .contains_key(&name.last_name.to_uppercase()));
    }
}

#[test]
fn constraints_accept_all_21_combinations() {
    for race in std::iter::once(None).chain(RaceEthnicity::ALL.map(Some)) {
        for sex in std::iter::once(None).chain(Sex::ALL.map(Some)) {
            let options = GenerateOptions {
                race_ethnicity: race,
                sex,
                seed: Some(99),
            };
            for name in generate_names(100, options).unwrap() {
                if let Some(category) = race {
                    assert_eq!(name.race_ethnicity, category);
                }
                if let Some(sex) = sex {
                    assert_eq!(name.sex, sex);
                }
            }
        }
    }
}

#[test]
fn seeded_calls_are_repeatable_and_use_all_128_bits() {
    for seed in [0, 42, 2020, 1 << 64, u128::MAX] {
        assert_eq!(
            generate_names(25, seeded(seed)).unwrap(),
            generate_names(25, seeded(seed)).unwrap()
        );
    }
    assert_ne!(
        generate_names(25, seeded(1)).unwrap(),
        generate_names(25, seeded(1 + (1 << 64))).unwrap()
    );
}

#[test]
fn seeded_output_is_frozen_for_constraint_paths() {
    let unconstrained = generate_names(3, seeded(2020)).unwrap();
    let actual: Vec<_> = unconstrained
        .iter()
        .map(|name| (name.full_name.as_str(), name.race_ethnicity, name.sex))
        .collect();
    assert_eq!(
        actual,
        vec![
            ("Miguel Ruiz", RaceEthnicity::Hispanic, Sex::Male),
            ("Jennifer Grace", RaceEthnicity::White, Sex::Female),
            ("Darlin Romero", RaceEthnicity::Hispanic, Sex::Female),
        ]
    );
    let constrained = generate_names(
        3,
        GenerateOptions {
            race_ethnicity: Some(RaceEthnicity::Hispanic),
            sex: Some(Sex::Female),
            seed: Some(2020),
        },
    )
    .unwrap();
    assert_eq!(
        constrained
            .iter()
            .map(|name| name.full_name.as_str())
            .collect::<Vec<_>>(),
        ["Esther Mendoza", "Daisy Ruiz", "Nancy Zhang"]
    );
}

#[test]
fn batches_and_single_calls_share_one_continuous_stream() {
    let expected = generate_names(11, seeded(7)).unwrap();
    let mut generator = NameGenerator::new(seeded(7)).unwrap();
    let mut actual = vec![generator.generate()];
    actual.extend(generator.generate_many(3).unwrap());
    actual.extend(generator.generate_many(7).unwrap());
    assert_eq!(actual, expected);
}

#[test]
fn invalid_batches_report_errors_without_advancing_the_stream() {
    assert!(matches!(
        generate_names(0, seeded(7)),
        Err(Error::InvalidCount)
    ));
    assert!(matches!(
        generate_names(usize::MAX, seeded(7)),
        Err(Error::Allocation(_))
    ));
    let mut generator = NameGenerator::new(seeded(7)).unwrap();
    assert!(matches!(
        generator.generate_many(0),
        Err(Error::InvalidCount)
    ));
    assert!(matches!(
        generator.generate_many(usize::MAX),
        Err(Error::Allocation(_))
    ));
    assert_eq!(
        generator.generate(),
        generate_names(1, seeded(7)).unwrap().remove(0)
    );
}

#[test]
fn constraints_parse_exact_public_values_and_reject_invalid_input() {
    for category in RaceEthnicity::ALL {
        assert_eq!(
            category.to_string().parse::<RaceEthnicity>().unwrap(),
            category
        );
    }
    for sex in Sex::ALL {
        assert_eq!(sex.to_string().parse::<Sex>().unwrap(), sex);
    }
    for value in ["White", "hispanic ", "unknown", ""] {
        assert!(matches!(
            value.parse::<RaceEthnicity>(),
            Err(Error::InvalidRaceEthnicity(_))
        ));
    }
    for value in ["Male", "female ", "unknown", ""] {
        assert!(matches!(value.parse::<Sex>(), Err(Error::InvalidSex(_))));
    }
    assert_eq!(
        Error::InvalidCount.to_string(),
        "count must be greater than zero"
    );
}

#[test]
fn unconstrained_generation_uses_entropy_and_allows_duplicates() {
    let first = generate_names(100, GenerateOptions::default()).unwrap();
    let second = generate_names(100, GenerateOptions::default()).unwrap();
    assert_ne!(first, second);
    let names = generate_names(10_000, seeded(7)).unwrap();
    let unique: std::collections::HashSet<_> = names.iter().map(|name| &name.full_name).collect();
    assert!(unique.len() < names.len());
}

#[test]
fn independent_threads_produce_repeatable_results() {
    let expected = generate_names(100, seeded(99)).unwrap();
    let threads: Vec<_> = (0..4)
        .map(|_| std::thread::spawn(|| generate_names(100, seeded(99)).unwrap()))
        .collect();
    for thread in threads {
        assert_eq!(thread.join().unwrap(), expected);
    }
}

fn assert_probability(observed_count: usize, expected: f64, n: usize, label: &str) {
    let observed = observed_count as f64 / n as f64;
    let tolerance = 6.0 * (expected * (1.0 - expected) / n as f64).sqrt() + 1.0 / n as f64;
    assert!(
        (observed - expected).abs() <= tolerance,
        "{label}: observed={observed:.6}, expected={expected:.6}, tolerance={tolerance:.6}"
    );
}

#[test]
fn census_weighted_distributions_hold_for_every_constraint_combination() {
    let source = source();
    let last_totals: [f64; 6] =
        std::array::from_fn(|i| source.last.iter().map(|row| row.count * row.race[i]).sum());
    for race in std::iter::once(None).chain(RaceEthnicity::ALL.map(Some)) {
        for sex in std::iter::once(None).chain(Sex::ALL.map(Some)) {
            let n = if race.is_none() && sex.is_none() {
                100_000
            } else {
                20_000
            };
            let weights: Vec<_> = source
                .first
                .iter()
                .map(|row| {
                    row.count
                        * race.map_or(1.0, |category| row.race[category as usize])
                        * sex.map_or(1.0, |sex| row.sex[sex as usize])
                })
                .collect();
            let total: f64 = weights.iter().sum();
            let race_expected: [f64; 6] = std::array::from_fn(|i| {
                race.map_or_else(
                    || {
                        source
                            .first
                            .iter()
                            .zip(&weights)
                            .map(|(row, weight)| weight * row.race[i])
                            .sum::<f64>()
                            / total
                    },
                    |category| if category as usize == i { 1.0 } else { 0.0 },
                )
            });
            let sex_expected: [f64; 2] = std::array::from_fn(|i| {
                sex.map_or_else(
                    || {
                        source
                            .first
                            .iter()
                            .zip(&weights)
                            .map(|(row, weight)| weight * row.sex[i])
                            .sum::<f64>()
                            / total
                    },
                    |sex| if sex as usize == i { 1.0 } else { 0.0 },
                )
            });
            let mut race_counts = [0; 6];
            let mut sex_counts = [0; 2];
            let mut first_counts = HashMap::<String, usize>::new();
            let mut last_counts = HashMap::<String, usize>::new();
            let mut generator = NameGenerator::new(GenerateOptions {
                race_ethnicity: race,
                sex,
                seed: Some(101),
            })
            .unwrap();
            for _ in 0..n {
                let name = generator.generate();
                race_counts[name.race_ethnicity as usize] += 1;
                sex_counts[name.sex as usize] += 1;
                *first_counts
                    .entry(name.first_name.to_uppercase())
                    .or_default() += 1;
                *last_counts
                    .entry(name.last_name.to_uppercase())
                    .or_default() += 1;
            }
            let label = format!("race={race:?}, sex={sex:?}");
            for i in 0..6 {
                assert_probability(race_counts[i], race_expected[i], n, &label);
            }
            for i in 0..2 {
                assert_probability(sex_counts[i], sex_expected[i], n, &label);
            }
            for name in FIRST_BUCKETS {
                let probability = weights[source.first_lookup[name]] / total;
                assert_probability(
                    *first_counts.get(name).unwrap_or(&0),
                    probability,
                    n,
                    &format!("{label} first={name}"),
                );
            }
            for name in LAST_BUCKETS {
                let row = &source.last[source.last_lookup[name]];
                let probability = (0..6)
                    .map(|i| race_expected[i] * row.count * row.race[i] / last_totals[i])
                    .sum();
                assert_probability(
                    *last_counts.get(name).unwrap_or(&0),
                    probability,
                    n,
                    &format!("{label} last={name}"),
                );
            }
        }
    }
}
