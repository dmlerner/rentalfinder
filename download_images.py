#!/usr/bin/env python3
"""
Download all listing images from apartments.com and cache them locally.

This script:
1. Reads extracted image URLs from image_urls.json
2. Downloads ALL images for each listing (not just thumbnails)
3. Stores images in .images/{listing_id}/0.jpg, 1.jpg, 2.jpg, etc.
4. Tracks download progress and errors
5. Uses parallel downloads for speed (4 workers)
"""

import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import requests
from tqdm import tqdm

# Configuration
IMAGES_DIR = Path(".images")
IMAGE_URLS_FILE = Path("image_urls.json")
MAX_WORKERS = 4  # Parallel download threads
RATE_LIMIT_DELAY = 0.05  # 50ms between requests per thread (20 req/sec total)
REQUEST_TIMEOUT = 10  # seconds
USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36"

# Global rate limiting
rate_limit_lock = threading.Lock()
last_request_time = 0


def download_image(url: str, output_path: Path) -> bool:
    """Download a single image from URL to output_path with rate limiting."""
    global last_request_time

    # Global rate limiting across all threads
    with rate_limit_lock:
        current_time = time.time()
        time_since_last = current_time - last_request_time
        if time_since_last < RATE_LIMIT_DELAY:
            time.sleep(RATE_LIMIT_DELAY - time_since_last)
        last_request_time = time.time()

    try:
        headers = {"User-Agent": USER_AGENT}
        response = requests.get(url, headers=headers, timeout=REQUEST_TIMEOUT)
        response.raise_for_status()

        # Create parent directory if needed
        output_path.parent.mkdir(parents=True, exist_ok=True)

        # Write image data temporarily
        with open(output_path, "wb") as f:
            f.write(response.content)

        # Check image dimensions - delete if too small
        from PIL import Image

        try:
            with Image.open(output_path) as img:
                width, height = img.size
                # Delete thumbnails (smaller than 400px on either dimension)
                if width < 400 or height < 400:
                    output_path.unlink()
                    return False  # Report as failed (too small)
        except Exception:
            # If we can't read it as an image, delete it
            output_path.unlink()
            return False

        return True
    except Exception:
        return False


def get_image_extension(url: str) -> str:
    """Extract image extension from URL, default to .jpg"""
    if ".png" in url.lower():
        return ".png"
    elif ".gif" in url.lower():
        return ".gif"
    elif ".webp" in url.lower():
        return ".webp"
    else:
        return ".jpg"


def download_task(listing_id, idx, image_url, image_dir):
    """Task to download a single image."""
    ext = get_image_extension(image_url)
    image_path = image_dir / f"{idx}{ext}"

    # Skip if already downloaded
    if image_path.exists():
        return "skipped"

    # Download image
    success = download_image(image_url, image_path)
    return "success" if success else "failed"


def main():
    """Download all images from extracted URLs using parallel workers."""
    # Check if image_urls.json exists
    if not IMAGE_URLS_FILE.exists():
        print(f"Error: {IMAGE_URLS_FILE} not found!")
        print("Run extract_image_urls.py first to extract image URLs from cache.")
        return

    # Create images directory
    IMAGES_DIR.mkdir(exist_ok=True)

    # Load extracted image URLs
    with open(IMAGE_URLS_FILE) as f:
        listings_images = json.load(f)

    print(f"Found {len(listings_images)} listings with images")

    total_images = sum(data["count"] for data in listings_images.values())
    print(f"Total images to download: {total_images}")
    print(f"Using {MAX_WORKERS} parallel workers")

    # Prepare download tasks
    tasks = []
    for listing_id, data in listings_images.items():
        image_dir = IMAGES_DIR / listing_id
        for idx, image_url in enumerate(data["images"]):
            tasks.append((listing_id, idx, image_url, image_dir))

    # Download with thread pool
    downloaded = 0
    skipped = 0
    failed = 0

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        # Submit all tasks
        future_to_task = {executor.submit(download_task, *task): task for task in tasks}

        # Process results as they complete
        with tqdm(total=total_images, desc="Downloading images") as progress_bar:
            for future in as_completed(future_to_task):
                result = future.result()
                if result == "success":
                    downloaded += 1
                elif result == "skipped":
                    skipped += 1
                elif result == "failed":
                    failed += 1
                progress_bar.update(1)

    # Print summary
    print(f"\n{'='*60}")
    print("Download complete!")
    print(f"{'='*60}")
    print(f"Downloaded: {downloaded}")
    print(f"Skipped (already exists): {skipped}")
    print(f"Failed: {failed}")
    print(f"Total: {total_images}")
    print(f"\nImages stored in: {IMAGES_DIR.absolute()}")
    print(f"Average images per listing: {total_images / len(listings_images):.1f}")


if __name__ == "__main__":
    main()
