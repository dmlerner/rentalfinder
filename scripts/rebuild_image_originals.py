"""Re-download full-resolution images from Zillow into images_original/.

Why: an earlier image-downsample backfill resized in-place, deleting the
full-res originals from `images/`. This script restores them by
re-fetching each `image_urls` entry stored in the listings DB into a
parallel `images_original/<folder>/image_N.jpg` tree.

Idempotent: skips files that already exist in images_original/. Safe to
re-run after partial progress.

Usage:
    python scripts/rebuild_image_originals.py [--limit N] [--concurrency 16]
"""

from __future__ import annotations

import argparse
import logging
import sqlite3
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import requests

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
log = logging.getLogger(__name__)

# Kept consistent with src/pipeline/images/downloader.py to derive folder names.
import re


def _sanitize_folder_name(address: str, city: str) -> str:
    if address and city:
        name = f"{address}, {city}"
    elif address:
        name = address
    elif city:
        name = f"(Undisclosed), {city}"
    else:
        return ""
    return re.sub(r'[<>:"/\\|?*]', "", name)[:100]


def _parse_image_urls(image_urls) -> list[str]:
    if isinstance(image_urls, str):
        return [u.strip() for u in image_urls.split(",") if u.strip()]
    return list(image_urls) if image_urls else []


def _download_one(url: str, path: Path, timeout: int = 20) -> tuple[bool, int]:
    """Returns (saved, bytes)."""
    if path.exists() and path.stat().st_size > 1000:
        return False, 0  # already have it
    try:
        resp = requests.get(url, timeout=timeout)
    except requests.RequestException as e:
        log.debug(f"GET {url} -> {e}")
        return False, 0
    if resp.status_code != 200 or len(resp.content) < 1000:
        return False, 0
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(resp.content)
    return True, len(resp.content)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db", default="listings.db")
    p.add_argument("--out", default="images_original")
    p.add_argument("--max-images-per-listing", type=int, default=10,
                   help="Match downloader's per-listing cap (default 10).")
    p.add_argument("--limit", type=int, default=None,
                   help="Only process N listings (for testing).")
    p.add_argument("--concurrency", type=int, default=16)
    args = p.parse_args()

    out_root = Path(args.out)
    out_root.mkdir(exist_ok=True)

    c = sqlite3.connect(args.db)
    rows = c.execute(
        "SELECT address, city, image_urls FROM listings "
        "WHERE image_urls IS NOT NULL AND image_urls != '' AND image_urls != '[]'"
    ).fetchall()
    if args.limit:
        rows = rows[: args.limit]
    log.info(f"Considering {len(rows)} listings with images")

    # Build (url, out_path) work units.
    jobs: list[tuple[str, Path]] = []
    for address, city, image_urls in rows:
        folder = _sanitize_folder_name(address or "", city or "")
        if not folder:
            continue
        urls = _parse_image_urls(image_urls)[: args.max_images_per_listing]
        for i, url in enumerate(urls, 1):
            jobs.append((url, out_root / folder / f"image_{i}.jpg"))

    pending = [(u, p) for u, p in jobs if not (p.exists() and p.stat().st_size > 1000)]
    log.info(f"{len(jobs)} total image slots, {len(pending)} to fetch")

    saved = 0
    bytes_saved = 0
    failures = 0
    with ThreadPoolExecutor(max_workers=args.concurrency) as pool:
        futures = {pool.submit(_download_one, u, p): (u, p) for u, p in pending}
        for done in as_completed(futures):
            ok, n = done.result()
            if ok:
                saved += 1
                bytes_saved += n
            else:
                failures += 1
            if (saved + failures) % 500 == 0:
                log.info(f"  progress: {saved} saved, {failures} failed, "
                         f"{bytes_saved / 1024 / 1024:.0f} MB so far")

    log.info(f"Done. {saved} saved ({bytes_saved / 1024 / 1024:.1f} MB), {failures} failed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
