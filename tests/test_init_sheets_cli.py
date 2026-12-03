"""Tests for --init-sheets CLI command."""

import subprocess
import sys


def test_init_sheets_help():
    """--init-sheets appears in help."""
    result = subprocess.run(
        [sys.executable, "-m", "src.weekly_pipeline", "--help"],
        capture_output=True,
        text=True
    )

    assert "--init-sheets" in result.stdout
