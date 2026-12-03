"""Type information for the private Rust extension."""

class DataIntegrityError(RuntimeError): ...
class UnsupportedConstraintError(ValueError): ...

def generate_names(
    count: int,
    *,
    race_ethnicity: str | None = None,
    sex: str | None = None,
    seed: int | None = None,
) -> list[tuple[str, str, str, str, str, str, str]]: ...
