#!/bin/bash
# Run test coverage with different configurations

# Activate venv - FAIL if it doesn't exist
if [ ! -f "venv/bin/activate" ]; then
    echo "ERROR: venv not found. Please create virtual environment first."
    exit 1
fi

source venv/bin/activate
echo "✓ Using virtual environment"

echo "=== Fast Coverage (unit tests only) ==="
python -m pytest tests/unit/ --cov=. --cov-report=term-missing --cov-report=html:htmlcov_unit -q

echo ""
echo "=== Full Coverage (unit + mocked integration) ==="
python -m pytest tests/unit/ tests/integration_mocked/ --cov=. --cov-report=term-missing --cov-report=html:htmlcov_full -q

echo ""
echo "Coverage reports generated:"
echo "  - Unit only: htmlcov_unit/index.html"
echo "  - Full (with mocked): htmlcov_full/index.html"
