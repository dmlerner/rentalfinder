# Tests

Three categories of tests for the rental finder scraper.

## Test Categories

### 1. Unit Tests (`tests/unit/`)

Fast tests for individual components in isolation.

```bash
pytest tests/unit/ -m unit
```

Tests:
- `test_page_cache.py` - PageCache functionality
- `test_database.py` - Database operations
- `test_howloud_client.py` - HowLoud client logic

**Characteristics:**
- No external dependencies
- No network calls
- No browser automation
- Fast (< 1 second total)

### 2. Real Integration Tests (`tests/integration/`)

Tests that hit real external services. Slower, may fail if services are down.

```bash
pytest tests/integration/ -m integration
```

Tests:
- `test_real_scraping.py` - Actual Apartments.com scraping
- `test_real_howloud.py` - Real HowLoud API calls
- `test_real_database.py` - Database with realistic data

**Characteristics:**
- Hits real Apartments.com
- Requires HowLoud API key (skips if not available)
- Requires internet connection
- Slow (10-30 seconds)
- May be flaky due to external dependencies

**Requirements:**
- For HowLoud tests: Set `HOWLOUD_API_KEY` env var or have `howloudapikey.txt` file

### 3. Mocked Integration Tests (`tests/integration_mocked/`)

Integration tests with mocked external dependencies. Fast and reliable.

```bash
pytest tests/integration_mocked/ -m integration_mocked
```

Tests:
- `test_mocked_scraping.py` - Scraping with mocked browser
- `test_mocked_howloud.py` - HowLoud with mocked API responses
- `test_mocked_end_to_end.py` - Full workflows with mocks

**Characteristics:**
- No real network calls
- No browser automation
- Uses `responses` library to mock HTTP
- Uses `unittest.mock` to mock browser
- Independent of cache (can clear cache without breaking tests)
- Fast (< 5 seconds total)

## Running Tests

### Run all tests
```bash
pytest
```

### Run by category
```bash
pytest -m unit                    # Unit tests only
pytest -m integration             # Real integration tests only
pytest -m integration_mocked      # Mocked integration tests only
```

### Run specific test file
```bash
pytest tests/unit/test_page_cache.py
```

### Run with coverage
```bash
pytest --cov=. --cov-report=html
```

### Run verbose
```bash
pytest -v
```

### Skip slow tests (integration only)
```bash
pytest -m "not integration"
```

## Test Organization

```
tests/
├── unit/                      # Unit tests (fast, isolated)
│   ├── test_page_cache.py
│   ├── test_database.py
│   └── test_howloud_client.py
├── integration/               # Real API tests (slow, requires network)
│   ├── test_real_scraping.py
│   ├── test_real_howloud.py
│   └── test_real_database.py
├── integration_mocked/        # Mocked integration (fast, no network)
│   ├── test_mocked_scraping.py
│   ├── test_mocked_howloud.py
│   └── test_mocked_end_to_end.py
└── README.md                  # This file
```

## Continuous Integration

For CI pipelines, run fast tests first:

```bash
# Fast feedback (< 10 seconds)
pytest -m "unit or integration_mocked"

# Full test suite including slow tests
pytest
```

## Troubleshooting

**HowLoud tests skipped:**
- Set `HOWLOUD_API_KEY` environment variable or create `howloudapikey.txt` file

**Browser tests failing:**
- Run `playwright install firefox` to install browser binaries

**Cache-related test failures:**
- Clear cache: `python main.py --clear-cache`
- Note: Mocked integration tests don't depend on cache

**Import errors:**
- Make sure you're running from the project root directory
- Activate virtual environment: `source venv/bin/activate`
