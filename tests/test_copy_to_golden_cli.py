"""Tests for --copy-to-golden CLI command."""

import subprocess
import sys


def test_copy_to_golden_help():
    """--copy-to-golden appears in help."""
    result = subprocess.run(
        [sys.executable, "-m", "src.weekly_pipeline", "--help"],
        capture_output=True,
        text=True
    )

    assert "--copy-to-golden" in result.stdout
