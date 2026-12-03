use std::{collections::HashSet, sync::OnceLock};

use bytes::Bytes;
use parquet::{
    basic::{ConvertedType, Type},
    file::{reader::FileReader, serialized_reader::SerializedFileReader},
    record::RowAccessor,
};
use rand_core::RngCore;
use sha2::{Digest, Sha256};

use crate::{Error, RaceEthnicity, Sex};

const FIRST_ARTIFACT: &str = "census_2020_first_names_cleaned.parquet";
const SURNAME_ARTIFACT: &str = "census_2020_cleaned.parquet";
const FIRST_BYTES: &[u8] = include_bytes!(
    "../src/realistic_us_name_generator/data/census/census_2020_first_names_cleaned.parquet"
);
const SURNAME_BYTES: &[u8] =
    include_bytes!("../src/realistic_us_name_generator/data/census/census_2020_cleaned.parquet");

static TABLES: OnceLock<Result<Tables, Error>> = OnceLock::new();

pub(crate) struct FirstName {
    pub display: String,
    count: f64,
    race: [f64; 6],
    sex: [f64; 2],
    pub race_cdf: Vec<f64>,
    pub sex_cdf: Vec<f64>,
}

pub(crate) struct Tables {
    pub first_names: Vec<FirstName>,
    pub surnames: Vec<String>,
    pub surname_cdfs: [Vec<f64>; 6],
    pub data_revision: String,
    // Seven race choices (including unconstrained) times three sex choices.
    first_cdfs: [OnceLock<Result<Vec<f64>, Error>>; 21],
}

impl Tables {
    pub fn first_cdf(
        &self,
        race_ethnicity: Option<RaceEthnicity>,
        sex: Option<Sex>,
    ) -> Result<&[f64], Error> {
        let key = race_ethnicity.map_or(0, |category| category.index() + 1) * 3
            + sex.map_or(0, |sex| sex.index() + 1);
        self.first_cdfs[key]
            .get_or_init(|| conditional_cdf(&self.first_names, race_ethnicity, sex))
            .as_ref()
            .map(Vec::as_slice)
            .map_err(Clone::clone)
    }
}

pub(crate) fn tables() -> Result<&'static Tables, Error> {
    TABLES.get_or_init(prepare).as_ref().map_err(Clone::clone)
}

fn prepare() -> Result<Tables, Error> {
    let first_rows = read_rows(FIRST_BYTES, true)?;
    let surname_rows = read_rows(SURNAME_BYTES, false)?;
    let first_names = first_rows
        .into_iter()
        .map(|row| {
            Ok(FirstName {
                display: display_case(&row.name),
                count: row.count,
                race: row.race,
                sex: row.sex,
                race_cdf: make_cdf(&row.race)?,
                sex_cdf: make_cdf(&row.sex)?,
            })
        })
        .collect::<Result<Vec<_>, Error>>()?;
    let mut surname_cdfs: [Vec<f64>; 6] = std::array::from_fn(|_| Vec::new());
    for (category, cdf) in surname_cdfs.iter_mut().enumerate() {
        let weights: Vec<_> = surname_rows
            .iter()
            .map(|row| row.count * row.race[category])
            .collect();
        *cdf = make_cdf(&weights)?;
    }
    Ok(Tables {
        first_names,
        surnames: surname_rows
            .into_iter()
            .map(|row| display_case(&row.name))
            .collect(),
        surname_cdfs,
        data_revision: compute_data_revision(FIRST_BYTES, SURNAME_BYTES),
        first_cdfs: std::array::from_fn(|_| OnceLock::new()),
    })
}

struct RawName {
    name: String,
    count: f64,
    race: [f64; 6],
    sex: [f64; 2],
}

fn read_rows(bytes: &'static [u8], first: bool) -> Result<Vec<RawName>, Error> {
    let artifact = if first {
        FIRST_ARTIFACT
    } else {
        SURNAME_ARTIFACT
    };
    let reader = SerializedFileReader::new(Bytes::from_static(bytes))?;
    validate_schema(&reader, first)?;
    let mut names = HashSet::new();
    let mut rows = Vec::new();
    for row in reader.get_row_iter(None)? {
        let row = row?;
        let name = row.get_string(0)?.trim().to_uppercase();
        if name.is_empty() || name == "ALL OTHER NAMES" || !names.insert(name.clone()) {
            return Err(Error::DataIntegrity(format!(
                "{artifact}: empty, aggregate, or duplicate name {name:?}"
            )));
        }
        let count = row.get_long(2)?;
        if count < 0 {
            return Err(Error::DataIntegrity(format!(
                "{artifact}: negative count for {name:?}"
            )));
        }
        // Public AIAN/API order differs from the physical Census column order.
        let race = normalize([
            row.get_double(5)?,
            row.get_double(6)?,
            row.get_double(8)?,
            row.get_double(7)?,
            row.get_double(9)?,
            row.get_double(10)?,
        ])?;
        let sex = if first {
            normalize([row.get_double(11)?, row.get_double(12)?])?
        } else {
            [0.5, 0.5] // Surname rows do not publish a sex marginal.
        };
        rows.push(RawName {
            name,
            count: count as f64,
            race,
            sex,
        });
    }
    if rows.is_empty() {
        return Err(Error::DataIntegrity(format!("{artifact}: no names")));
    }
    Ok(rows)
}

fn validate_schema(reader: &SerializedFileReader<Bytes>, first: bool) -> Result<(), Error> {
    let metadata = reader.metadata().file_metadata();
    let columns = metadata.schema_descr().columns();
    let names = [
        "name",
        "rank",
        "count",
        "prop100k",
        "cum_prop100k",
        "pctwhite",
        "pctblack",
        "pctapi",
        "pctaian",
        "pct2prace",
        "pcthispanic",
        "pctmale",
        "pctfemale",
    ];
    let expected_count = if first { 13 } else { 11 };
    if columns.len() != expected_count {
        return Err(Error::DataIntegrity("unexpected column count".into()));
    }
    for (index, column) in columns.iter().enumerate() {
        let physical_type = match index {
            0 => Type::BYTE_ARRAY,
            1 | 2 => Type::INT64,
            _ => Type::DOUBLE,
        };
        let converted_type = if index == 0 {
            ConvertedType::UTF8
        } else {
            ConvertedType::NONE
        };
        let definition_level = i16::from(first && index == 1);
        if column.name() != names[index]
            || column.physical_type() != physical_type
            || column.converted_type() != converted_type
            || column.max_def_level() != definition_level
            || column.max_rep_level() != 0
            || column.path().parts().len() != 1
        {
            return Err(Error::DataIntegrity(format!(
                "schema mismatch for column {}",
                names[index]
            )));
        }
    }
    let table_name = if first {
        "census-first-name"
    } else {
        "census-surname"
    };
    for (key, value) in [
        ("ethnicolr.schema_version", "1"),
        ("ethnicolr.table", table_name),
    ] {
        let matches = metadata
            .key_value_metadata()
            .into_iter()
            .flatten()
            .filter(|entry| entry.key == key)
            .collect::<Vec<_>>();
        if matches.len() != 1 || matches[0].value.as_deref() != Some(value) {
            return Err(Error::DataIntegrity(format!(
                "missing or invalid {key} metadata"
            )));
        }
    }
    Ok(())
}

fn normalize<const N: usize>(mut values: [f64; N]) -> Result<[f64; N], Error> {
    if values
        .iter()
        .any(|value| !value.is_finite() || *value < 0.0)
    {
        return Err(Error::DataIntegrity(
            "negative or non-finite percentage".into(),
        ));
    }
    let total: f64 = values.iter().sum();
    if !total.is_finite() || total <= 0.0 {
        return Err(Error::DataIntegrity("nonpositive percentage total".into()));
    }
    for value in &mut values {
        *value /= total;
    }
    Ok(values)
}

fn conditional_cdf(
    names: &[FirstName],
    race_ethnicity: Option<RaceEthnicity>,
    sex: Option<Sex>,
) -> Result<Vec<f64>, Error> {
    let weights: Vec<_> = names
        .iter()
        .map(|name| {
            let mut weight = name.count;
            if let Some(category) = race_ethnicity {
                weight *= name.race[category.index()];
            }
            if let Some(sex) = sex {
                weight *= name.sex[sex.index()];
            }
            weight
        })
        .collect();
    if weights.iter().sum::<f64>() <= 0.0 {
        return Err(Error::UnsupportedConstraint {
            race_ethnicity,
            sex,
        });
    }
    make_cdf(&weights)
}

fn make_cdf(weights: &[f64]) -> Result<Vec<f64>, Error> {
    if weights
        .iter()
        .any(|weight| !weight.is_finite() || *weight < 0.0)
    {
        return Err(Error::DataIntegrity("negative or non-finite weight".into()));
    }
    let total: f64 = weights.iter().sum();
    if !total.is_finite() || total <= 0.0 {
        return Err(Error::DataIntegrity("nonpositive total weight".into()));
    }
    let mut running = 0.0;
    let mut cdf: Vec<_> = weights
        .iter()
        .map(|weight| {
            running += weight;
            (running / total).clamp(0.0, 1.0)
        })
        .collect();
    *cdf.last_mut()
        .expect("positive total implies at least one row") = 1.0;
    Ok(cdf)
}

pub(crate) fn draw(rng: &mut impl RngCore, cdf: &[f64]) -> usize {
    // A versioned 53-bit draw in [0, 1). Consume exactly one u64 each time.
    let uniform = (rng.next_u64() >> 11) as f64 * (1.0 / 9_007_199_254_740_992.0);
    cdf.partition_point(|probability| *probability <= uniform)
}

fn display_case(name: &str) -> String {
    let mut result = String::with_capacity(name.len());
    let mut boundary = true;
    for ch in name.chars() {
        if matches!(ch, ' ' | '-' | '\'') {
            result.push(ch);
            boundary = true;
        } else if ch.is_alphabetic() {
            if boundary {
                result.extend(ch.to_uppercase());
            } else {
                result.extend(ch.to_lowercase());
            }
            boundary = false;
        } else {
            result.push(ch);
            boundary = false;
        }
    }
    result
}

fn compute_data_revision(first: &[u8], surname: &[u8]) -> String {
    let mut digest = Sha256::new();
    digest.update(b"realistic-us-name-generator-data-v1\0");
    for (artifact, bytes) in [(FIRST_ARTIFACT, first), (SURNAME_ARTIFACT, surname)] {
        digest.update(artifact.as_bytes());
        digest.update(b"\0");
        digest.update(b"1\0");
        digest.update(Sha256::digest(bytes));
        digest.update(b"\0");
    }
    format!("sha256:{:x}", digest.finalize())
}

impl From<parquet::errors::ParquetError> for Error {
    fn from(error: parquet::errors::ParquetError) -> Self {
        Self::DataIntegrity(error.to_string())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use rand_core::impls;

    struct FixedRng(u64);

    impl RngCore for FixedRng {
        fn next_u32(&mut self) -> u32 {
            self.0 as u32
        }
        fn next_u64(&mut self) -> u64 {
            self.0
        }
        fn fill_bytes(&mut self, dest: &mut [u8]) {
            impls::fill_bytes_via_next(self, dest);
        }
        fn try_fill_bytes(&mut self, dest: &mut [u8]) -> Result<(), rand_core::Error> {
            self.fill_bytes(dest);
            Ok(())
        }
    }

    #[test]
    fn draw_skips_zero_weight_and_includes_last_supported_row() {
        let cdf = make_cdf(&[0.0, 1.0, 0.0, 1.0, 0.0]).unwrap();
        assert_eq!(draw(&mut FixedRng(0), &cdf), 1);
        assert_eq!(draw(&mut FixedRng(1 << 63), &cdf), 3);
        assert_eq!(draw(&mut FixedRng(u64::MAX), &cdf), 3);
    }

    #[test]
    fn invalid_weights_and_percentages_are_rejected() {
        for weights in [
            &[][..],
            &[0.0, 0.0],
            &[-1.0, 2.0],
            &[f64::NAN],
            &[f64::INFINITY],
        ] {
            assert!(make_cdf(weights).is_err());
        }
        for percentages in [
            [0.0, 0.0],
            [-1.0, 2.0],
            [f64::INFINITY, 1.0],
            [f64::NAN, 1.0],
        ] {
            assert!(normalize(percentages).is_err());
        }
    }

    #[test]
    fn unsupported_joint_constraint_does_not_block_supported_constraint() {
        let names = vec![FirstName {
            display: "A".into(),
            count: 10.0,
            race: [0.0, 0.0, 0.0, 0.0, 0.0, 1.0],
            sex: [1.0, 0.0],
            race_cdf: vec![],
            sex_cdf: vec![],
        }];
        assert!(matches!(
            conditional_cdf(&names, Some(RaceEthnicity::Hispanic), Some(Sex::Female)),
            Err(Error::UnsupportedConstraint { .. })
        ));
        assert_eq!(
            conditional_cdf(&names, Some(RaceEthnicity::Hispanic), None).unwrap(),
            vec![1.0]
        );
    }

    #[test]
    fn casing_preserves_source_spelling_and_separators() {
        for (source, expected) in [
            ("MARY", "Mary"),
            ("O'NEAL", "O'Neal"),
            ("DE LA CRUZ", "De La Cruz"),
            ("MARY-JANE", "Mary-Jane"),
            ("MCDONALD", "Mcdonald"),
        ] {
            let display = display_case(source);
            assert_eq!(display, expected);
            assert_eq!(display.to_uppercase(), source);
        }
    }

    #[test]
    fn wrong_schema_and_corrupt_bytes_are_rejected() {
        let reader = SerializedFileReader::new(Bytes::from_static(FIRST_BYTES)).unwrap();
        assert!(validate_schema(&reader, false).is_err());
        assert!(read_rows(b"not a parquet file", true).is_err());
    }
}
