"""Milestone 1 packaging and import smoke tests."""

from __future__ import annotations

import hashlib
import os
import subprocess
import tarfile
import zipfile
from email.parser import BytesParser
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]

EXPECTED_RESOURCES = {
    "realistic_us_name_generator/data/census/census_2020_first_names.parquet": (
        "855bd167a4268d8a086920dbae2312d3c7bf6ef56515825621cdcfb38d5d51ba"
    ),
    "realistic_us_name_generator/data/census/census_2020.parquet": (
        "3cf460768b310aa39dc86eb8eeb609792f496c2ecb54fb559999255b980575bd"
    ),
    "realistic_us_name_generator/data/census/census_2020_first_names_cleaned.parquet": (
        "31fff2089c39772dc0256c43b6b158b942f39b74eb60458ef2ca2f77b5dd46e6"
    ),
    "realistic_us_name_generator/data/census/census_2020_cleaned.parquet": (
        "0c472de9be56d1c7c935eaef8b4684e9bc6d94e46b5e1ba5105c1d8671c325fd"
    ),
}


def build_wheel(out_dir: Path) -> Path:
    subprocess.run(
        ["uv", "build", "--wheel", "--out-dir", str(out_dir)],
        cwd=REPO_ROOT,
        check=True,
        capture_output=True,
        encoding="utf-8",
    )
    wheels = list(out_dir.glob("*.whl"))
    assert len(wheels) == 1, f"expected exactly one wheel, got {wheels}"
    return wheels[0]


@pytest.fixture(scope="module")
def wheel_path(tmp_path_factory) -> Path:
    out = tmp_path_factory.mktemp("wheel-build")
    return build_wheel(out)


def test_import_smoke() -> None:
    import realistic_us_name_generator

    assert realistic_us_name_generator.__all__ == [
        "DataIntegrityError",
        "GeneratedName",
        "UnsupportedConstraintError",
        "generate_names",
        "render_username",
        "render_usernames",
    ]
    assert callable(realistic_us_name_generator.generate_names)


def test_packaged_parquet_digests_match_recorded_artifacts() -> None:
    import realistic_us_name_generator.data.census as census

    for member, digest in EXPECTED_RESOURCES.items():
        raw = (Path(census.__file__).parent / Path(member).name).read_bytes()
        assert hashlib.sha256(raw).hexdigest() == digest


def test_wheel_contains_parquet_resources_with_expected_digests(
    wheel_path: Path,
) -> None:
    with zipfile.ZipFile(wheel_path) as archive:
        names = set(archive.namelist())
        for member, digest in EXPECTED_RESOURCES.items():
            assert member in names, f"wheel is missing {member}"
            assert hashlib.sha256(archive.read(member)).hexdigest() == digest
        for name in ("curation_policy.json", "curation_manifest.json"):
            member = "realistic_us_name_generator/data/census/" + name
            assert member in names, f"wheel is missing {member}"
            assert archive.read(member) == (REPO_ROOT / "src" / member).read_bytes()


def test_wheel_contains_extension_and_types_without_runtime_dependencies(wheel_path):
    assert "-abi3-" in wheel_path.name
    with zipfile.ZipFile(wheel_path) as archive:
        names = archive.namelist()
        assert any(
            name.startswith("realistic_us_name_generator/_native")
            and name.endswith((".pyd", ".so"))
            for name in names
        )
        assert "realistic_us_name_generator/_native.pyi" in names
        assert "realistic_us_name_generator/py.typed" in names
        metadata = next(name for name in names if name.endswith(".dist-info/METADATA"))
        assert (
            not BytesParser()
            .parsebytes(archive.read(metadata))
            .get_all("Requires-Dist")
        )


def test_source_distribution_contains_sources_and_rebuilds(tmp_path):
    subprocess.run(
        ["uv", "build", "--sdist", "--out-dir", str(tmp_path)],
        cwd=REPO_ROOT,
        check=True,
        capture_output=True,
        encoding="utf-8",
    )
    (sdist,) = tmp_path.glob("*.tar.gz")
    with tarfile.open(sdist) as archive:
        members = {name.split("/", 1)[1] for name in archive.getnames() if "/" in name}
        assert {
            "Cargo.toml",
            "Cargo.lock",
            "pyproject.toml",
            "LICENSE",
            "rust/lib.rs",
            "rust/python.rs",
            "scripts/make_accounts.py",
            "scripts/clean_name_data.py",
            "src/realistic_us_name_generator/generator.py",
            "src/realistic_us_name_generator/_native.pyi",
            "src/realistic_us_name_generator/py.typed",
            *("src/" + resource for resource in EXPECTED_RESOURCES),
        } <= members
        assert not any(name.endswith((".pyd", ".so", ".pyc")) for name in members)
    # Reuse compiled dependencies; build the crate itself from the archive.
    result = subprocess.run(
        ["uv", "build", "--wheel", str(sdist), "--out-dir", str(tmp_path / "rebuilt")],
        cwd=tmp_path,
        capture_output=True,
        encoding="utf-8",
        env={**os.environ, "CARGO_TARGET_DIR": str(REPO_ROOT / "target")},
    )
    assert result.returncode == 0, result.stderr
    assert len(list((tmp_path / "rebuilt").glob("*.whl"))) == 1
