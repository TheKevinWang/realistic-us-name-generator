"""Command-line interface tests via the installed console script."""

from __future__ import annotations

import csv
import dataclasses
import io
import json
import struct
import subprocess

import pytest

from realistic_us_name_generator import DataIntegrityError, generate_names
from realistic_us_name_generator._constants import (
    RACE_ETHNICITY_CATEGORIES,
    SEX_CATEGORIES,
)
from realistic_us_name_generator.cli import main


def _run(console_script: str, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [console_script, *args],
        capture_output=True,
    )


def _decode(result: subprocess.CompletedProcess) -> tuple[str, str]:
    return result.stdout.decode("utf-8", errors="replace"), result.stderr.decode(
        "utf-8", errors="replace"
    )


def test_jsonl_output(console_script: str) -> None:
    result = _run(
        console_script,
        "generate",
        "--count",
        "3",
        "--race-ethnicity",
        "hispanic",
        "--sex",
        "female",
        "--seed",
        "2020",
    )
    out, err = _decode(result)
    assert result.returncode == 0
    assert err == ""
    lines = [json.loads(line) for line in out.strip().splitlines()]
    assert len(lines) == 3
    expected_fields = [
        "first_name",
        "last_name",
        "full_name",
        "race_ethnicity",
        "sex",
        "reference_population",
        "data_revision",
    ]
    for record in lines:
        assert list(record) == expected_fields
        assert record["race_ethnicity"] == "hispanic"
        assert record["sex"] == "female"
        assert record["full_name"] == f"{record['first_name']} {record['last_name']}"


def test_csv_output(console_script: str) -> None:
    result = _run(
        console_script, "generate", "--count", "3", "--seed", "2020", "--format", "csv"
    )
    out, err = _decode(result)
    assert result.returncode == 0
    assert err == ""
    rows = list(csv.reader(io.StringIO(out)))
    assert rows[0] == [
        "first_name",
        "last_name",
        "full_name",
        "race_ethnicity",
        "sex",
        "reference_population",
        "data_revision",
    ]
    assert len(rows) == 4
    assert out.count("\r") == 0  # platform-independent \n line endings


def test_seeded_output_matches_direct_api(console_script: str) -> None:
    result = _run(console_script, "generate", "--count", "3", "--seed", "2020")
    out, _ = _decode(result)
    cli_records = [json.loads(line) for line in out.strip().splitlines()]
    api_records = [
        dataclasses.asdict(record) for record in generate_names(count=3, seed=2020)
    ]
    assert cli_records == api_records


def test_default_count_is_one(console_script: str) -> None:
    result = _run(console_script, "generate", "--seed", "2020")
    out, _ = _decode(result)
    assert len(out.strip().splitlines()) == 1


def test_repeated_seeded_invocation_is_byte_identical(console_script: str) -> None:
    first = _run(console_script, "generate", "--count", "5", "--seed", "2020")
    second = _run(console_script, "generate", "--count", "5", "--seed", "2020")
    assert first.stdout == second.stdout
    assert first.returncode == 0


@pytest.mark.parametrize(
    "args",
    [
        ["generate", "--count", "0"],
        ["generate", "--count", "-3"],
        ["generate", "--count", "abc"],
        ["generate", "--count", str(2 ** (8 * struct.calcsize("P")))],
        ["generate", "--race-ethnicity", "White"],
        ["generate", "--race-ethnicity", "unknown"],
        ["generate", "--sex", "Male"],
        ["generate", "--sex", "other"],
        ["generate", "--seed", "-1"],
        ["generate", "--seed", "340282366920938463463374607431768211456"],
        ["generate", "--format", "yaml"],
        ["bogus"],
    ],
)
def test_invalid_invocations_return_status_2_with_empty_stdout(
    console_script: str, args: list[str]
) -> None:
    result = _run(console_script, *args)
    out, err = _decode(result)
    assert result.returncode == 2
    assert out == ""
    assert err.startswith("error:")


def test_data_error_returns_status_1(monkeypatch, capsys) -> None:
    import realistic_us_name_generator.cli as cli

    def boom(**kwargs):
        raise DataIntegrityError("corrupt artifact")

    monkeypatch.setattr(cli, "generate_names", boom)
    status = cli.main(["generate", "--count", "2"])
    captured = capsys.readouterr()
    assert status == 1
    assert captured.out == ""
    assert "data error:" in captured.err
    assert "Traceback" not in captured.err


def test_main_returns_status_2_for_bad_args(capsys) -> None:
    status = main(["generate", "--count", "abc"])
    captured = capsys.readouterr()
    assert status == 2
    assert captured.out == ""
    assert captured.err.startswith("error:")


def test_generate_help_lists_all_choices_and_disclaimer(console_script: str) -> None:
    result = _run(console_script, "generate", "--help")
    out, err = _decode(result)
    assert result.returncode == 0
    for category in RACE_ETHNICITY_CATEGORIES:
        assert category in out
    for sex in SEX_CATEGORIES:
        assert sex in out
    assert "sampling strata" in out
    assert err == ""


def test_top_level_help_lists_generate_and_disclaimer(console_script: str) -> None:
    result = _run(console_script, "--help")
    out, err = _decode(result)
    assert result.returncode == 0
    assert "generate" in out
    assert "sampling strata" in out
