use realistic_us_name_generator::{generate_names, GenerateOptions, RaceEthnicity, Sex};

fn main() -> Result<(), Box<dyn std::error::Error>> {
    for name in generate_names(
        3,
        GenerateOptions {
            race_ethnicity: Some(RaceEthnicity::Hispanic),
            sex: Some(Sex::Female),
            seed: Some(2020),
        },
    )? {
        println!("{} ({}, {})", name.full_name, name.race_ethnicity, name.sex);
    }
    Ok(())
}
