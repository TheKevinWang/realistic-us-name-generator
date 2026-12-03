//! Generate population-weighted US names using bundled Census 2020 data.
//!
//! The tables are embedded in the compiled program. No Python interpreter,
//! data-path configuration, or runtime download is required.
//!
//! ```
//! use realistic_us_name_generator::{generate_names, GenerateOptions, RaceEthnicity, Sex};
//!
//! let names = generate_names(3, GenerateOptions {
//!     race_ethnicity: Some(RaceEthnicity::Hispanic),
//!     sex: Some(Sex::Female),
//!     seed: Some(2020),
//! })?;
//! assert_eq!(names.len(), 3);
//! assert!(names.iter().all(|name| name.sex == Sex::Female));
//! # Ok::<(), realistic_us_name_generator::Error>(())
//! ```
//!
//! A generated part is recorded in the cleaned source table. Full-name pairs
//! are sampled with replacement; they are not observed person records.
//! Demographic fields describe sampling strata, not facts about real people.
//! See the repository specification (`SPEC.md`) for source limitations and
//! sampling equations.

mod data;
mod model;
#[cfg(feature = "python")]
mod python;

use data::{draw, tables, Tables};
use rand_chacha::ChaCha12Rng;
use rand_core::{OsRng, SeedableRng};

pub use model::{Error, GenerateOptions, GeneratedName, RaceEthnicity, Sex};

pub const REFERENCE_POPULATION: &str = "U.S. Census 2020 frequently occurring name tables";

/// Generate a batch using an independent random stream for this call.
///
/// `count` must be greater than zero. An integer seed makes calls with equal
/// options repeatable for the same crate version and data revision. Sampling
/// is shared with the Python bindings, including the versioned random stream.
/// Use [`NameGenerator`] to retain a stream across multiple calls.
pub fn generate_names(count: usize, options: GenerateOptions) -> Result<Vec<GeneratedName>, Error> {
    let mut names = allocate_batch(count)?;
    let mut generator = NameGenerator::new(options)?;
    names.extend((0..count).map(|_| generator.generate()));
    Ok(names)
}

/// A reusable generator with its own random stream and shared cached tables.
///
/// ```
/// use realistic_us_name_generator::{GenerateOptions, NameGenerator};
/// let mut generator = NameGenerator::new(GenerateOptions {
///     seed: Some(42),
///     ..Default::default()
/// })?;
/// let first = generator.generate();
/// let next = generator.generate_many(10)?;
/// assert_eq!(next.len(), 10);
/// println!("{}", first.full_name);
/// # Ok::<(), realistic_us_name_generator::Error>(())
/// ```
///
/// The first initialization prepares the embedded tables once per process.
/// Later generators share immutable tables and cached conditional weights.
/// Independent generators can be used on different threads.
pub struct NameGenerator {
    tables: &'static Tables,
    first_cdf: &'static [f64],
    options: GenerateOptions,
    rng: ChaCha12Rng,
}

impl NameGenerator {
    /// Initialize embedded data, constraints, and the local random stream.
    pub fn new(options: GenerateOptions) -> Result<Self, Error> {
        let tables = tables()?;
        let first_cdf = tables.first_cdf(options.race_ethnicity, options.sex)?;
        let rng = if let Some(seed) = options.seed {
            // Explicit expansion preserves all 128 bits and fixes the replay
            // contract independently of SeedableRng::seed_from_u64.
            let mut bytes = [0; 32];
            bytes[..16].copy_from_slice(&seed.to_le_bytes());
            ChaCha12Rng::from_seed(bytes)
        } else {
            ChaCha12Rng::from_rng(OsRng).map_err(|err| Error::Entropy(err.to_string()))?
        };
        Ok(Self {
            tables,
            first_cdf,
            options,
            rng,
        })
    }

    /// Generate one name, advancing this generator's random stream.
    pub fn generate(&mut self) -> GeneratedName {
        let first = &self.tables.first_names[draw(&mut self.rng, self.first_cdf)];
        let category = self
            .options
            .race_ethnicity
            .unwrap_or_else(|| RaceEthnicity::ALL[draw(&mut self.rng, &first.race_cdf)]);
        let sex = self
            .options
            .sex
            .unwrap_or_else(|| Sex::ALL[draw(&mut self.rng, &first.sex_cdf)]);
        let surname_index = draw(&mut self.rng, &self.tables.surname_cdfs[category.index()]);
        let last = &self.tables.surnames[surname_index];
        GeneratedName {
            first_name: first.display.clone(),
            last_name: last.clone(),
            full_name: format!("{} {last}", first.display),
            race_ethnicity: category,
            sex,
            reference_population: REFERENCE_POPULATION,
            data_revision: &self.tables.data_revision,
        }
    }

    /// Generate a positive-size batch, continuing the current stream.
    /// Invalid count or capacity leaves the stream unchanged.
    pub fn generate_many(&mut self, count: usize) -> Result<Vec<GeneratedName>, Error> {
        let mut names = allocate_batch(count)?;
        names.extend((0..count).map(|_| self.generate()));
        Ok(names)
    }

    /// SHA-256 revision of the exact embedded tables, shared with Python.
    pub fn data_revision(&self) -> &'static str {
        &self.tables.data_revision
    }
}

fn allocate_batch(count: usize) -> Result<Vec<GeneratedName>, Error> {
    if count == 0 {
        return Err(Error::InvalidCount);
    }
    let mut records = Vec::new();
    records
        .try_reserve_exact(count)
        .map_err(|err| Error::Allocation(err.to_string()))?;
    Ok(records)
}
