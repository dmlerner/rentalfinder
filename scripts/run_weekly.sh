#!/bin/bash
# scripts/run_weekly.sh
# Wrapper script for cron to run the weekly pipeline

set -e

PROJECT_DIR="/home/you/Drive/coding/rentalfinder"
LOG_DIR="$PROJECT_DIR/logs"
VENV="$PROJECT_DIR/venv"

mkdir -p "$LOG_DIR"

cd "$PROJECT_DIR"

# Activate venv and run
source "$VENV/bin/activate"

# Run with test mode if TEST_MODE env var is set
if [ "$TEST_MODE" = "1" ]; then
    python -m src.weekly_pipeline --test >> "$LOG_DIR/weekly_$(date +%Y%m%d).log" 2>&1
else
    python -m src.weekly_pipeline >> "$LOG_DIR/weekly_$(date +%Y%m%d).log" 2>&1
fi
