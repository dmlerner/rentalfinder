#!/bin/bash
# scripts/run_pipeline.sh
# Hands-off rental pipeline - run with: ./scripts/run_pipeline.sh [--production]

set -e

cd "/home/you/Drive/coding/rentalfinder"
source venv/bin/activate

echo "=== Starting Rental Pipeline $(date) ==="

# Check for production flag
if [ "$1" = "--production" ]; then
    MODE=""
    echo "Running in PRODUCTION mode (emails Dana)"
else
    MODE="--test"
    echo "Running in TEST mode (emails Alex)"
fi

# Use xvfb-run for virtual display (required for Playwright non-headless)
xvfb-run --auto-servernum --server-args="-screen 0 1366x768x24" \
    python -m src.weekly_pipeline $MODE

echo "=== Pipeline Complete $(date) ==="
