use std::{error, fmt, str::FromStr};

/// Race/Hispanic-origin sampling stratum from the Census tables.
///
/// This describes the sampling path, not the identity of a real person.
#[derive(Clone, Copy, Debug, Eq, Hash, PartialEq)]
pub enum RaceEthnicity {
    White,
    Black,
    Aian,
    Api,
    TwoOrMoreRaces,
    Hispanic,
}

impl RaceEthnicity {
    /// Versioned sampling order, including the source-column reordering.
    pub const ALL: [Self; 6] = [
        Self::White,
        Self::Black,
        Self::Aian,
        Self::Api,
        Self::TwoOrMoreRaces,
        Self::Hispanic,
    ];

    pub const fn as_str(self) -> &'static str {
        match self {
            Self::White => "white",
            Self::Black => "black",
            Self::Aian => "aian",
            Self::Api => "api",
            Self::TwoOrMoreRaces => "two_or_more_races",
            Self::Hispanic => "hispanic",
        }
    }

    pub(crate) const fn index(self) -> usize {
        self as usize
    }
}

impl fmt::Display for RaceEthnicity {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(self.as_str())
    }
}

impl FromStr for RaceEthnicity {
    type Err = Error;

    fn from_str(value: &str) -> Result<Self, Self::Err> {
        Self::ALL
            .into_iter()
            .find(|category| category.as_str() == value)
            .ok_or_else(|| Error::InvalidRaceEthnicity(value.to_owned()))
    }
}

/// Sex sampling stratum published in the Census first-name table.
#[derive(Clone, Copy, Debug, Eq, Hash, PartialEq)]
pub enum Sex {
    Male,
    Female,
}

impl Sex {
    pub const ALL: [Self; 2] = [Self::Male, Self::Female];

    pub const fn as_str(self) -> &'static str {
        match self {
            Self::Male => "male",
            Self::Female => "female",
        }
    }

    pub(crate) const fn index(self) -> usize {
        self as usize
    }
}

impl fmt::Display for Sex {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(self.as_str())
    }
}

impl FromStr for Sex {
    type Err = Error;

    fn from_str(value: &str) -> Result<Self, Self::Err> {
        Self::ALL
            .into_iter()
            .find(|sex| sex.as_str() == value)
            .ok_or_else(|| Error::InvalidSex(value.to_owned()))
    }
}

/// Optional constraints and seed. The default samples without constraints
/// using fresh operating-system entropy.
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub struct GenerateOptions {
    pub race_ethnicity: Option<RaceEthnicity>,
    pub sex: Option<Sex>,
    /// Replay is guaranteed for the same Rust crate version, data revision,
    /// and options. Rust and Python bindings use the same random stream.
    pub seed: Option<u128>,
}

/// An attested first-and-last name combination and its sampling provenance.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct GeneratedName {
    pub first_name: String,
    pub last_name: String,
    pub full_name: String,
    pub race_ethnicity: RaceEthnicity,
    pub sex: Sex,
    pub reference_population: &'static str,
    pub data_revision: &'static str,
}

/// Errors are reported before generation returns any records.
#[derive(Clone, Debug, Eq, PartialEq)]
#[non_exhaustive]
pub enum Error {
    InvalidCount,
    InvalidRaceEthnicity(String),
    InvalidSex(String),
    UnsupportedConstraint {
        race_ethnicity: Option<RaceEthnicity>,
        sex: Option<Sex>,
    },
    DataIntegrity(String),
    Entropy(String),
    Allocation(String),
}

impl fmt::Display for Error {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::InvalidCount => f.write_str("count must be greater than zero"),
            Self::InvalidRaceEthnicity(value) => write!(
                f,
                "race_ethnicity must be white, black, aian, api, two_or_more_races, or hispanic; got {value:?}"
            ),
            Self::InvalidSex(value) => {
                write!(f, "sex must be male or female; got {value:?}")
            }
            Self::UnsupportedConstraint { race_ethnicity, sex } => write!(
                f,
                "constraint (race_ethnicity={race_ethnicity:?}, sex={sex:?}) has no supporting first names"
            ),
            Self::DataIntegrity(message) => write!(f, "invalid Census data: {message}"),
            Self::Entropy(message) => write!(f, "cannot obtain random seed: {message}"),
            Self::Allocation(message) => write!(f, "cannot allocate requested names: {message}"),
        }
    }
}

impl error::Error for Error {}
