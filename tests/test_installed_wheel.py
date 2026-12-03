"""Isolated installed-wheel verification.

Builds the wheel, installs only it and its declared dependencies into a
temporary environment offline, then runs the library and the console command
from a working directory outside the repository.
"""

from __future__ import annotations

import csv
import dataclasses
import io
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from realistic_us_name_generator import generate_names

REPO_ROOT = Path(__file__).resolve().parents[1]


def _build_wheel(out_dir: Path) -> Path:
    subprocess.run(
        ["uv", "build", "--wheel", "--out-dir", str(out_dir)],
        cwd=REPO_ROOT,
        check=True,
        capture_output=True,
        encoding="utf-8",
    )
    wheels = list(out_dir.glob("*.whl"))
    assert len(wheels) == 1
    return wheels[0]


@pytest.fixture(scope="module")
def installed_venv(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("installed-wheel")
    wheel = _build_wheel(tmp)
    venv = tmp / "venv"
    subprocess.run(
        ["uv", "venv", str(venv), "--python", sys.executable],
        cwd=REPO_ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
    python = venv / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    subprocess.run(
        ["uv", "pip", "install", "--offline", "--python", str(python), str(wheel)],
        cwd=REPO_ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
    return tmp, python


def _direct_record() -> dict:
    return dataclasses.asdict(generate_names(seed=2020)[0])


def test_installed_wheel_api_from_outside_checkout(installed_venv) -> None:
    tmp, python = installed_venv
    code = (
        "from realistic_us_name_generator import generate_names; "
        "import dataclasses, json; "
        "print(json.dumps(dataclasses.asdict(generate_names(seed=2020)[0]), sort_keys=True))"
    )
    result = subprocess.run(
        [str(python), "-c", code],
        cwd=tmp,
        check=True,
        capture_output=True,
        text=True,
    )
    assert json.loads(result.stdout.strip()) == _direct_record()


def test_installed_wheel_console_from_outside_checkout(installed_venv) -> None:
    tmp, python = installed_venv
    console = python.parent / (
        "realistic-us-names.exe" if sys.platform == "win32" else "realistic-us-names"
    )
    result = subprocess.run(
        [str(console), "generate", "--seed", "2020"],
        cwd=tmp,
        check=True,
        capture_output=True,
        text=True,
    )
    assert result.stderr == ""
    lines = [json.loads(line) for line in result.stdout.strip().splitlines()]
    assert len(lines) == 1
    assert lines[0] == _direct_record()


def test_installed_wheel_api_exposes_generate_function(installed_venv) -> None:
    tmp, python = installed_venv
    result = subprocess.run(
        [
            str(python),
            "-c",
            "import realistic_us_name_generator; print(sorted(realistic_us_name_generator.__all__))",
        ],
        cwd=tmp,
        check=True,
        capture_output=True,
        text=True,
    )
    assert (
        result.stdout.strip()
        == "['DataIntegrityError', 'GeneratedName', 'UnsupportedConstraintError',"
        " 'generate_names', 'render_username', 'render_usernames']"
    )


def test_installed_wheel_uses_native_core_without_data_dependencies(installed_venv):
    tmp, python = installed_venv
    code = """
import importlib.util
import sys
from concurrent.futures import ThreadPoolExecutor
from realistic_us_name_generator import generate_names, _native

assert _native.__file__.endswith(('.pyd', '.so'))
assert importlib.util.find_spec('numpy') is None
assert importlib.util.find_spec('pyarrow') is None
with ThreadPoolExecutor(max_workers=8) as executor:
    records = list(executor.map(lambda seed: generate_names(25, seed=seed), range(8)))
assert records == [generate_names(25, seed=seed) for seed in range(8)]
for module in ('numpy', 'pyarrow', 'realistic_us_name_generator._data'):
    assert module not in sys.modules
print('native generation without data dependencies: ok')
"""
    result = subprocess.run(
        [str(python), "-c", code], cwd=tmp, check=True, capture_output=True, text=True
    )
    assert result.stdout.strip() == "native generation without data dependencies: ok"


def test_account_script_with_only_installed_wheel(installed_venv):
    tmp, python = installed_venv
    script = tmp / "make_accounts.py"
    shutil.copyfile(REPO_ROOT / "scripts/make_accounts.py", script)
    result = subprocess.run(
        [
            str(python),
            str(script),
            "--count",
            "3",
            "--seed",
            "2020",
            "--username-seed",
            "7",
            "--template",
            "{first|lower}.{last|lower}",
        ],
        cwd=tmp,
        check=True,
        capture_output=True,
        text=True,
    )
    rows = list(csv.reader(io.StringIO(result.stdout)))
    assert len(rows) == 3
    expected = generate_names(3, seed=2020)
    for row, record in zip(rows, expected, strict=True):
        assert row[0] == f"{record.first_name.lower()}.{record.last_name.lower()}"
        assert len(row[1]) == 16
        assert row[2] == record.full_name
