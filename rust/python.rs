//! Thin Python bindings; all data preparation and sampling stays in the core.

use pyo3::{
    exceptions::{PyMemoryError, PyRuntimeError, PyValueError},
    import_exception,
    prelude::*,
    types::PyString,
};

use crate::{Error, GenerateOptions};

import_exception!(realistic_us_name_generator.errors, DataIntegrityError);
import_exception!(
    realistic_us_name_generator.errors,
    UnsupportedConstraintError
);

type Record<'py> = (
    String,
    String,
    String,
    &'static str,
    &'static str,
    Bound<'py, PyString>,
    Bound<'py, PyString>,
);

fn python_error(error: Error) -> PyErr {
    let message = error.to_string();
    match error {
        Error::DataIntegrity(_) => DataIntegrityError::new_err(message),
        Error::UnsupportedConstraint { .. } => UnsupportedConstraintError::new_err(message),
        Error::Allocation(_) => PyMemoryError::new_err(message),
        Error::Entropy(_) => PyRuntimeError::new_err(message),
        _ => PyValueError::new_err(message),
    }
}

#[pyfunction]
#[pyo3(signature = (count, *, race_ethnicity=None, sex=None, seed=None))]
fn generate_names<'py>(
    py: Python<'py>,
    count: usize,
    race_ethnicity: Option<&str>,
    sex: Option<&str>,
    seed: Option<u128>,
) -> PyResult<Vec<Record<'py>>> {
    let options = GenerateOptions {
        race_ethnicity: race_ethnicity
            .map(str::parse)
            .transpose()
            .map_err(python_error)?,
        sex: sex.map(str::parse).transpose().map_err(python_error)?,
        seed,
    };
    // Detach before touching OnceLock-backed tables: another initializing
    // thread must be able to reattach without deadlocking on the GIL.
    let names = py
        .detach(|| crate::generate_names(count, options))
        .map_err(python_error)?;
    // A successful batch contains at least one record and shares provenance.
    let reference_population = PyString::new(py, names[0].reference_population);
    let data_revision = PyString::new(py, names[0].data_revision);
    Ok(names
        .into_iter()
        .map(|name| {
            (
                name.first_name,
                name.last_name,
                name.full_name,
                name.race_ethnicity.as_str(),
                name.sex.as_str(),
                reference_population.clone(),
                data_revision.clone(),
            )
        })
        .collect())
}

#[pymodule]
fn _native(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(generate_names, module)?)?;
    module.add(
        "DataIntegrityError",
        module.py().get_type::<DataIntegrityError>(),
    )?;
    module.add(
        "UnsupportedConstraintError",
        module.py().get_type::<UnsupportedConstraintError>(),
    )?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use pyo3::exceptions::PyException;

    #[test]
    fn errors_preserve_python_exception_contract() {
        Python::initialize();
        Python::attach(|py| {
            py.import("sys")
                .unwrap()
                .getattr("path")
                .unwrap()
                .call_method1("insert", (0, concat!(env!("CARGO_MANIFEST_DIR"), "/src")))
                .unwrap();
            assert!(python_error(Error::DataIntegrity("broken".into()))
                .is_instance_of::<DataIntegrityError>(py));
            assert!(python_error(Error::UnsupportedConstraint {
                race_ethnicity: None,
                sex: None
            })
            .is_instance_of::<UnsupportedConstraintError>(py));
            assert!(python_error(Error::InvalidCount).is_instance_of::<PyValueError>(py));
            assert!(python_error(Error::Allocation("too large".into()))
                .is_instance_of::<PyMemoryError>(py));
            assert!(python_error(Error::Entropy("unavailable".into()))
                .is_instance_of::<PyRuntimeError>(py));
            assert!(DataIntegrityError::new_err("broken").is_instance_of::<PyException>(py));
        });
    }
}
