#!/bin/bash
# Setup pre-commit hooks for Sapling

echo "Setting up pre-commit hooks..."

# Create hooks directory
mkdir -p .sl/hooks

# Create pre-commit hook script
cat > .sl/hooks/pre-commit.sh << 'HOOK_EOF'
#!/bin/bash
# Pre-commit hook for Sapling
# Runs black formatter and fast tests

set -e

echo "Running pre-commit hooks..."

# Activate virtual environment
if [ -f venv/bin/activate ]; then
    source venv/bin/activate
fi

# Run black formatter
echo "→ Running black formatter..."
black . --quiet
if [ $? -ne 0 ]; then
    echo "✗ Black formatting failed"
    exit 1
fi

# Stage any changes made by black
sl add

# Run fast tests (excludes network tests)
echo "→ Running tests (excluding network tests)..."
./run_tests.sh --tb=short -q
if [ $? -ne 0 ]; then
    echo "✗ Tests failed"
    exit 1
fi

echo "✓ Pre-commit hooks passed"
exit 0
HOOK_EOF

# Make hook executable
chmod +x .sl/hooks/pre-commit.sh

# Configure Sapling to use the hook
cat > .sl/hgrc << 'CONFIG_EOF'
[hooks]
# Pre-commit hook to run black formatter and fast tests
pre-commit = .sl/hooks/pre-commit.sh
CONFIG_EOF

echo "✓ Pre-commit hooks configured successfully"
echo ""
echo "The hook will:"
echo "  1. Run black formatter on all Python files"
echo "  2. Run tests (excluding network tests - 113 tests)"
echo "  3. Block commits if tests fail"
