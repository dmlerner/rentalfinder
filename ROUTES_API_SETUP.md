# Routes API Setup for Drive Time Calculation

## Overview

To calculate 0-traffic drive times from downtown to all listings, you need to enable the **Google Routes API**.

## Quick Setup

1. Visit the activation URL for your project:
   https://console.developers.google.com/apis/api/routes.googleapis.com/overview?project=462282986314

2. Click **"Enable"** button

3. Wait 1-2 minutes for the API to propagate

4. Run the drive time calculation script:
   ```bash
   python3 calculate_drive_times.py
   ```

## What This Does

- Calculates drive time from **Downtown** to each listing
- Uses `routingPreference: TRAFFIC_UNAWARE` to get 0-traffic baseline times
- Caches all results in `.distance_cache/` directory
- Stores times in database (`drive_time_minutes` and `drive_distance_miles` columns)
- Shows up as new column in TUI (press 'd' key to sort)

## API Costs

The Routes API is included in Google Maps Platform:
- **Free tier**: $200/month credit (~28,000 route requests)
- **Cost per request**: ~$0.007
- **For 280 listings**: ~$2 one-time cost (then cached forever)

## Downtown Location

Default origin: **Downtown**
- Coordinates: 39.7392, -104.9903
- The heart of downtown

## Usage

### Calculate drive times for all listings
```bash
python3 calculate_drive_times.py
```

### Recalculate all (ignore cache)
```bash
python3 calculate_drive_times.py --force
```

### Custom rate limit (default 50/sec)
```bash
python3 calculate_drive_times.py --rate-limit 10
```

## Files Created

- `distance_cache.py` - Cache implementation for distance results
- `distance_client.py` - Routes API client with caching
- `calculate_drive_times.py` - Script to calculate drive times
- `.distance_cache/` - Cache directory (auto-created)

## Troubleshooting

If you get permission errors:
1. Make sure the API is enabled (visit the URL above)
2. Wait a few minutes for changes to propagate
3. Verify your API key has Routes API access
4. Check your Google Cloud billing is active

## Example Output

```
Found 280 listings with coordinates
Origin: Downtown
  Coordinates: 39.7392, -104.9903
Rate limit: 50.0 requests/second

[1/280] Ruby at The Society
  Listing: b9zgw08
  Coords: 39.7401, -104.9912
  ✓ Drive time: 8.5 min (3.2 mi)

[2/280] Elan Luxo II
  Listing: 20e17j8
  Coords: 39.7412, -104.9923
  → Cache hit: 6.3 min drive

...

=== Drive Time Calculation Complete ===
Total listings: 280
Calculated: 278
Failed: 2
Skipped (already calculated): 0

Cache Statistics:
  Hits: 45
  Misses: 233
  Hit rate: 16.2%
  Cache entries: 278
  Cache size: 0.52 MB
```
