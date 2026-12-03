"""Shared fixtures for the test suite."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest


def find_console_script() -> Path:
    """Locate the installed `realistic-us-names` console script."""
    executable_dir = Path(sys.executable).parent
    candidates = [
        executable_dir / "realistic-us-names.exe",
        executable_dir / "realistic-us-names",
        executable_dir.parent / "bin" / "realistic-us-names",
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    raise AssertionError("realistic-us-names console script not found")


@pytest.fixture(scope="session")
def console_script() -> str:
    return str(find_console_script())
