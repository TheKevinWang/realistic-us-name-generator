"""Account-generation script tests run through subprocess."""

from __future__ import annotations

import csv
import io
import re
import stat
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "make_accounts.py"


def _run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        capture_output=True,
        cwd=ROOT,
    )


def _decode(result: subprocess.CompletedProcess) -> tuple[str, str]:
    return result.stdout.decode("utf-8", errors="replace"), result.stderr.decode(
        "utf-8", errors="replace"
    )


def _rows(out: str) -> list[list[str]]:
    return list(csv.reader(io.StringIO(out)))


def test_default_invocation_writes_default_shape() -> None:
    result = _run("--count", "3", "--seed", "2020", "--username-seed", "7")
    out, err = _decode(result)
    assert result.returncode == 0
    assert err == ""
    rows = _rows(out)
    assert len(rows) == 3
    for username, password, full_name in rows:
        assert re.fullmatch(r"[a-z0-9]+\.[a-z0-9]+\.[0-9]{4}", username)
        assert len(password) == 16
        assert full_name


def test_template_flag_changes_shape() -> None:
    result = _run(
        "--count",
        "3",
        "--seed",
        "2020",
        "--username-seed",
        "7",
        "--template",
        "{fi|lower}{last|lower}{num:3}",
    )
    out, err = _decode(result)
    assert result.returncode == 0
    assert err == ""
    for username, _password, _full_name in _rows(out):
        assert re.fullmatch(r"[a-z][a-z' .-]*[0-9]{3}", username)


def test_repeated_templates_mix_only_given_shapes() -> None:
    result = _run(
        "--count",
        "10",
        "--seed",
        "2020",
        "--username-seed",
        "7",
        "--template",
        "{first|lower|alnum}.{last|lower|alnum}.{num:2}",
        "--template",
        "{first|lower|alnum}_{last|lower|alnum}{num:2}",
    )
    out, err = _decode(result)
    assert result.returncode == 0
    assert err == ""
    usernames = [row[0] for row in _rows(out)]
    assert len(usernames) == 10
    for username in usernames:
        assert re.fullmatch(
            r"[a-z0-9]+\.[a-z0-9]+\.[0-9]{2}|[a-z0-9]+_[a-z0-9]+[0-9]{2}",
            username,
        )
    assert {("." in username) for username in usernames} == {True, False}


def test_username_seed_reproduces_byte_identical_output() -> None:
    first = _run("--count", "3", "--seed", "2020", "--username-seed", "7")
    second = _run("--count", "3", "--seed", "2020", "--username-seed", "7")
    assert first.returncode == 0
    assert second.returncode == 0
    # Passwords are unseeded by contract, so reproducibility means the
    # username and full-name columns are byte-identical across invocations.
    rows_first = [row[:1] + row[2:] for row in _rows(_decode(first)[0])]
    rows_second = [row[:1] + row[2:] for row in _rows(_decode(second)[0])]
    assert rows_first == rows_second


def test_different_username_seeds_change_usernames_not_names() -> None:
    first = _run("--count", "5", "--seed", "2020", "--username-seed", "7")
    second = _run("--count", "5", "--seed", "2020", "--username-seed", "8")
    assert first.returncode == 0
    assert second.returncode == 0
    rows_first = _rows(_decode(first)[0])
    rows_second = _rows(_decode(second)[0])
    assert [row[0] for row in rows_first] != [row[0] for row in rows_second]
    assert [row[2] for row in rows_first] == [row[2] for row in rows_second]


def test_max_length_is_honored() -> None:
    result = _run(
        "--count",
        "8",
        "--seed",
        "2020",
        "--username-seed",
        "3",
        "--max-length",
        "20",
        "--template",
        "{fi|lower}{last|lower|alnum}.{num:2}",
        "--template",
        "{fi|lower}.{li|lower}.{num:2}",
    )
    out, err = _decode(result)
    assert result.returncode == 0
    assert err == ""
    for username, _password, _full_name in _rows(out):
        assert len(username) <= 20


def test_username_regex_is_honored() -> None:
    result = _run(
        "--count",
        "5",
        "--seed",
        "2020",
        "--username-seed",
        "3",
        "--username-regex",
        r"[a-z]+\.[a-z]+\.[0-9]{4}",
    )
    out, err = _decode(result)
    assert result.returncode == 0
    assert err == ""
    for username, _password, _full_name in _rows(out):
        assert re.fullmatch(r"[a-z]+\.[a-z]+\.[0-9]{4}", username)


def test_dedupe_yields_distinct_usernames() -> None:
    result = _run("--count", "8", "--seed", "2020", "--username-seed", "5", "--dedupe")
    out, err = _decode(result)
    assert result.returncode == 0
    assert err == ""
    usernames = [row[0] for row in _rows(out)]
    assert len(set(usernames)) == 8


def test_impossible_username_regex_fails_without_output() -> None:
    result = _run("--count", "3", "--seed", "2020", "--username-regex", r"[0-9]+z")
    out, err = _decode(result)
    assert result.returncode == 2
    assert out == ""
    assert err.startswith("error:")


def test_output_flag_writes_file(tmp_path: Path) -> None:
    target = tmp_path / "accounts.csv"
    target.write_text("previous export", encoding="utf-8")
    result = _run(
        "--count",
        "3",
        "--seed",
        "2020",
        "--username-seed",
        "7",
        "--output",
        str(target),
    )
    out, err = _decode(result)
    assert result.returncode == 0
    assert out == ""
    assert err == ""
    content = target.read_text(encoding="utf-8")
    assert "\r" not in content
    assert len(_rows(content)) == 3
    if sys.platform != "win32":
        assert stat.S_IMODE(target.stat().st_mode) & 0o077 == 0


def test_invalid_template_preserves_existing_output(tmp_path: Path) -> None:
    target = tmp_path / "accounts.csv"
    target.write_bytes(b"previous export")
    result = _run("--template", "{typo}", "--output", str(target))
    out, err = _decode(result)
    assert result.returncode == 2
    assert out == ""
    assert "unknown token" in err
    assert target.read_bytes() == b"previous export"
    assert list(tmp_path.iterdir()) == [target]


def test_passwords_vary_across_rows_with_both_seeds_fixed() -> None:
    result = _run("--count", "5", "--seed", "2020", "--username-seed", "7")
    out, _ = _decode(result)
    passwords = [row[1] for row in _rows(out)]
    assert len(set(passwords)) == len(passwords)


def test_invalid_count_returns_status_2() -> None:
    result = _run("--count", "0")
    out, err = _decode(result)
    assert result.returncode == 2
    assert out == ""
    assert "error:" in err
