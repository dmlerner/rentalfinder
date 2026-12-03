# Rental Finder

Apartment listing scraper for San Diego (and other cities). Scrapes Apartments.com and stores listings in SQLite.

## Setup

1. Create virtual environment and install dependencies:
```bash
python3 -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
pip install -r requirements.txt
```

2. Install Playwright browsers:
```bash
playwright install firefox
```

3. Make wrapper scripts executable (Linux/Mac):
```bash
chmod +x rental review scrape
```

4. Run the interactive browser:
```bash
./review
```

**Note:** The wrapper scripts (`./rental`, `./review`, `./scrape`) automatically activate the venv for you, so you never need to manually run `source venv/bin/activate`!

## Performance

- **Runs in headless mode** using Firefox with stealth techniques
- **~80 listings per page**
- **~13 seconds per page** (including 2-second delay)
- **~240 listings in 40 seconds** (3 pages)
- For 1,000 listings: ~2.7 minutes

## Important Notes

- Uses Firefox in headless mode (better anti-bot evasion than Chromium)
- Respectful 2-second delays between pages
- Automatic deduplication in database

## Usage

**Quick Start** - Use the wrapper scripts (no need to activate venv manually):

### Interactive TUI Browser - Review and rate listings:
```bash
./review                    # Browse all listings interactively
./review --max-price 2500   # With price filter
./review --min-beds 2       # With bedroom filter
```

### Scrape listings:
```bash
./scrape                    # San Diego, 5 pages (default)
./scrape --pages 10         # More pages
./scrape --city "Los Angeles" --state CA --pages 10  # Different city
```

### General commands:
```bash
./rental --stats            # Show database statistics
./rental --list             # Show all listings (text format)
```

---

**Alternative** - Direct Python usage (requires manual venv activation):

```bash
source venv/bin/activate    # Activate venv first

python main.py              # Basic scraping
python main.py --review     # Interactive TUI browser
python main.py --stats      # Database statistics
```

### TUI Browser Controls

Once in the interactive browser (`./review`):
- `Y` - Rate as YES (interested)
- `N` - Rate as NO (rejected)
- `M` - Rate as MAYBE
- `j/k` or `up/down` - Navigate between listings
- `o` or `Enter` - Open current listing in browser
- `a` - Show area statistics
- `q` - Quit

## Data Structure

Each listing includes:
- Title/property name
- Address, city, state, zip
- Price (monthly rent)
- Bedrooms/bathrooms
- Square footage
- URL to listing
- Amenities
- Images
- Coordinates (if available)

## Database

SQLite database (`listings.db`) with schema:
- Automatic deduplication by listing_id
- Timestamps for created/updated
- Indexed for fast queries

## Data Extracted

Each listing includes:
- Listing ID (unique)
- Title/Property name
- Full address
- Price (monthly rent)
- Number of bedrooms (0 for studio)
- Number of bathrooms
- Square footage (when available)
- Direct URL to listing
- Amenities
- Property image URL

## Example Output

```
Found 40 listings on page 1

Pinnacle Broadway
  Address: 1150 E St
  Price: $2283
  Beds/Baths: 1/1
  URL: https://www.apartments.com/pinnacle-broadway-san-diego-ca/jdfspp5/
```

## Future Enhancements

- Add Craigslist scraper for more coverage
- Add filters (price range, bed/bath requirements)
- Export to CSV/JSON
- Web interface for browsing
- Price tracking over time
- Email alerts for new listings
- Headless mode (requires stealth techniques)
