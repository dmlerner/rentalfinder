# Google Maps Geocoding Setup

## Overview

Instead of scraping apartments.com for zip codes and neighborhoods, we now use the **Google Maps Geocoding API** which:
- ✓ Is more reliable and accurate
- ✓ Fully cached (365-day TTL)
- ✓ Rate limited at 50 req/sec (Google's default limit)
- ✓ Never expires cached data unless you clear it
- ✓ Uses reverse geocoding (coordinates → address)

## Getting a Google Maps API Key

1. Go to [Google Cloud Console](https://console.cloud.google.com/)
2. Create a new project or select existing
3. Enable "Geocoding API"
4. Create credentials → API Key
5. (Recommended) Restrict the key to "Geocoding API" only

**Cost**: Free tier includes $200/month credit (~40,000 geocoding requests)

## Setup

Save your API key in one of these ways:

```bash
# Option 1: Create a file
echo "YOUR_API_KEY_HERE" > google_maps_api_key.txt

# Option 2: Environment variable
export GOOGLE_MAPS_API_KEY="YOUR_API_KEY_HERE"

# Option 3: Pass as argument
python backfill_with_google_maps.py --api-key YOUR_API_KEY_HERE
```

## Usage

### Basic backfill (updates only listings with "San Diego" or missing zip)
```bash
python backfill_with_google_maps.py
```

### Force update all listings
```bash
python backfill_with_google_maps.py --force
```

### Check cache stats
```bash
python backfill_with_google_maps.py --cache-stats
```

### Custom rate limit (default is 50 req/sec)
```bash
python backfill_with_google_maps.py --rate-limit 10
```

## Current Database State

- **360 total listings**
- **298 have "San Diego"** as city (need specific neighborhoods)
- **80 missing zip codes**
- **249 have coordinates** (can be updated with Google Maps)

## What Will Be Updated

For each listing with coordinates:
1. If `city = "San Diego"`: Updates to specific neighborhood name
2. If `zip_code` is NULL: Updates with correct zip code
3. All API responses are **cached forever** (365-day TTL)

## Cache Location

- Google Maps responses: `.geocode_cache/`
- Page cache (apartments.com): `.cache/`

Both are automatically managed with size limits.

## Example Run

```bash
$ python backfill_with_google_maps.py

Found 249 listings needing updates
Rate limit: 50.0 requests/second
Starting geocoding...

[1/249] Acqua Vista...
  Current: San Diego, ZIP N/A
  ✓ Updated: Pacific Beach, ZIP 92109

[2/249] Element...
  Current: San Diego, ZIP 92101
  → No updates needed

...

=== Backfill Complete ===
Processed: 249 listings in 5.2s
Success: 245
Failed: 4
Cache hits: 0/249 (0.0%)

Cache size: 2.34 MB (249 entries)
```

## Files Created

- `google_geocode_cache.py` - Cache implementation for geocoding results
- `google_geocoder.py` - Google Maps API client with caching
- `backfill_with_google_maps.py` - Main backfill script
