#!/bin/bash
# Wrapper script to run tests with venv automatically activated

# Change to script directory
cd "$(dirname "$0")"

# Activate venv - FAIL if it doesn't exist
if [ ! -f "venv/bin/activate" ]; then
    echo "ERROR: venv not found. Please create virtual environment first."
    exit 1
fi

source venv/bin/activate
echo "✓ Using virtual environment"

# Check if --network flag is provided
NETWORK_FLAG=false
for arg in "$@"; do
    if [ "$arg" = "--network" ]; then
        NETWORK_FLAG=true
        break
    fi
done

# If --network flag is not provided, skip tests that require network access
if [ "$NETWORK_FLAG" = false ]; then
    # Filter out --network from arguments and add marker to skip network tests
    FILTERED_ARGS=()
    for arg in "$@"; do
        if [ "$arg" != "--network" ]; then
            FILTERED_ARGS+=("$arg")
        fi
    done
    echo "ℹ Skipping tests that require network access (use --network to run all tests)"
    python -m pytest -m "not requires_network" "${FILTERED_ARGS[@]}"
else
    # Filter out --network from arguments
    FILTERED_ARGS=()
    for arg in "$@"; do
        if [ "$arg" != "--network" ]; then
            FILTERED_ARGS+=("$arg")
        fi
    done
    echo "✓ Running all tests including network tests"
    python -m pytest "${FILTERED_ARGS[@]}"
fi
