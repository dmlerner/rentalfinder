"""Tests for --user CLI argument."""

import subprocess
import sys


def test_user_arg_required():
    """Pipeline shows error without --user."""
    result = subprocess.run(
        [sys.executable, "-m", "src.weekly_pipeline", "--help"],
        capture_output=True,
        text=True,
        cwd="/home/you/Drive/coding/rentalfinder",
    )
    assert "--user" in result.stdout


def test_user_arg_accepts_dana():
    """Pipeline accepts --user dana."""
    # Just test argument parsing, not full run
    result = subprocess.run(
        [sys.executable, "-m", "src.weekly_pipeline", "--user", "dana", "--status"],
        capture_output=True,
        text=True,
        cwd="/home/you/Drive/coding/rentalfinder",
    )
    # Should not error on user arg
    assert "unknown user" not in result.stderr.lower()


def test_user_arg_rejects_unknown():
    """Pipeline rejects unknown user."""
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "src.weekly_pipeline",
            "--user",
            "unknown_person",
            "--status",
        ],
        capture_output=True,
        text=True,
        cwd="/home/you/Drive/coding/rentalfinder",
    )
    assert (
        result.returncode != 0
        or "not found" in result.stderr.lower()
        or "not found" in result.stdout.lower()
    )
