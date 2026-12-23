# this_file: tests/test_cli.py
"""Subprocess-based CLI smoke tests for twat-image."""

import re
import subprocess
import sys

import pytest

from twat_image.__main__ import COMMANDS


def run(*args: str) -> str:
    result = subprocess.run([sys.executable, "-m", "twat_image", *args], capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr
    return result.stdout


@pytest.mark.parametrize("args", [(), *((name,) for name in COMMANDS)])
def test_help_exits_zero(args: tuple[str, ...]) -> None:
    assert run(*args, "--help").strip(), "missing help text"


def test_version_leaf_prints_semver() -> None:
    assert re.search(r"\d+\.\d+\.\d+", run("version")), "missing version"
