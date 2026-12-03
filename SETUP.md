# Setup Guide

## Prerequisites

- Python 3.12+
- Node.js 20+ (only if working on the web frontend)

## Installation

### 1. Create a virtual environment

```bash
python3 -m venv venv
source venv/bin/activate
```

### 2. Install dependencies

```bash
pip install --upgrade pip
pip install -r requirements.txt
```

### 3. Configure API keys and credentials

The pipeline needs several API keys/credentials. Set via environment variables or files in the project root:

| Service | Env Var / File | How to Get |
|---------|---------------|------------|
| **Apify** (Zillow scraping) | `APIFY_TOKEN` | [apify.com](https://apify.com) - sign up, get token from Settings |
| **HowLoud** (noise scores) | `HOWLOUD_API_KEY` or `howloudapikey.txt` | [howloud.com](https://howloud.com) API access |
| **Google Maps** (geocoding + commutes) | `google_maps_api_key.txt` | Google Cloud Console - enable Geocoding + Distance Matrix APIs |
| **Google Sheets + Drive** | `google_sheets_credentials.json` | Google Cloud Console - service account with Sheets + Drive API access |
| **Claude AI** (analysis) | Uses `claudepool` | Anthropic API key configured in claudepool |

Census demographics uses local shapefiles in `data/census/` - no API key needed.

See `config.env.example` for additional optional settings (cache TTL, rate limits, etc.).

### 4. Set up user configs

Per-user YAML configs live in `config/users/`. See existing files (dana.yaml, kim.yaml) for the format. Each user also needs a Google Sheet ID mapped in `config/sheet_mappings.json`.

## Usage

### Run the pipeline

```bash
source venv/bin/activate

# Full pipeline for a user
python src/weekly_pipeline.py --user dana

# Test mode (emails go to dev, not user)
python src/weekly_pipeline.py --user dana --test

# Run specific phases only
python src/weekly_pipeline.py --user dana --phases scrape enrich

# Resume from a specific phase
python src/weekly_pipeline.py --user dana --from-phase claude_analysis

# Sequential mode (for debugging; streaming is default)
python src/weekly_pipeline.py --user dana --no-streaming
```

### Run tests

```bash
./run_tests.sh                    # All tests
pytest tests/unit/                # Unit tests only
./run_coverage.sh                 # With coverage report
```

### Web UI (in progress)

```bash
# Backend
cd backend && uvicorn main:app --reload
# API docs at http://localhost:8000/docs

# Frontend
cd frontend && npm install && npm run dev
# App at http://localhost:5173
```

## Troubleshooting

- **Import errors**: Make sure you're running from the project root with venv activated
- **APIFY_TOKEN not set**: Set the env var or the pipeline will fail at scrape phase
- **Google Sheets auth errors**: Ensure the service account email has Editor access to the target sheets
- **Tests failing**: Run `pip install -r requirements.txt` to ensure deps are current
