#!/usr/bin/env python3
"""
Simple web-based image viewer for rental listings.

Serves images from .images/ directory via a lightweight Flask server.
Works great over SSH with port forwarding: ssh -L 8080:localhost:8080 user@host

Usage:
    python image_viewer.py [--port 8080] [--listing LISTING_ID]
"""

import argparse
import json
from pathlib import Path

from flask import Flask, jsonify, render_template, send_from_directory

from src.database import ListingDatabase

app = Flask(__name__, template_folder="templates")

IMAGES_DIR = Path(".images")
IMAGE_URLS_FILE = Path("image_urls.json")


def _load_image_data() -> dict:
    """Load image URL data from cache file."""
    if IMAGE_URLS_FILE.exists():
        with open(IMAGE_URLS_FILE) as f:
            return json.load(f)
    return {}


def _get_listings_with_images(all_listings: list, image_data: dict) -> list:
    """Filter listings to those with downloaded images."""
    listings_with_images = []
    for listing in all_listings:
        listing_id = listing.get("listing_id")
        if listing_id and listing_id in image_data:
            image_dir = IMAGES_DIR / listing_id
            if image_dir.exists() and list(image_dir.glob("*")):
                listing["image_count"] = len(list(image_dir.glob("*")))
                listings_with_images.append(listing)
    return listings_with_images


@app.route("/")
def index():
    """Show grid of all listings with images."""
    db = ListingDatabase()
    all_listings = db.get_listings_with_ratings()
    db.close()

    image_data = _load_image_data()
    listings_with_images = _get_listings_with_images(all_listings, image_data)

    # Sort by price
    listings_with_images.sort(key=lambda x: x.get("price", 9999999))

    return render_template("listings_grid.html", listings=listings_with_images)


@app.route("/listing/<listing_id>")
def view_listing(listing_id):
    """View all images for a specific listing."""
    db = ListingDatabase()
    all_listings = db.get_listings_with_ratings()
    db.close()

    listing = next((l for l in all_listings if l.get("listing_id") == listing_id), None)

    if not listing:
        return f"Listing {listing_id} not found", 404

    # Get images for this listing
    image_dir = IMAGES_DIR / listing_id
    if not image_dir.exists():
        return f"No images for listing {listing_id}", 404

    # Get all image files, sorted by number
    image_files = sorted(
        image_dir.glob("*"), key=lambda x: int(x.stem) if x.stem.isdigit() else 999
    )

    images = [{"url": f"/images/{listing_id}/{img.name}"} for img in image_files]

    title = f"{listing.get('title', 'Listing')} - {len(images)} Photos"

    return render_template(
        "listing_detail.html", title=title, images=images, listing=listing
    )


@app.route("/images/<listing_id>/<filename>")
def serve_image(listing_id, filename):
    """Serve image file."""
    image_dir = IMAGES_DIR / listing_id
    return send_from_directory(image_dir, filename)


@app.route("/api/listings")
def api_listings():
    """API endpoint for listing data (for future TUI integration)."""
    db = ListingDatabase()
    listings = db.get_listings()
    db.close()

    image_data = _load_image_data()

    for listing in listings:
        listing_id = listing.get("listing_id")
        if listing_id and listing_id in image_data:
            listing["image_count"] = image_data[listing_id]["count"]

    return jsonify(listings)


def main():
    parser = argparse.ArgumentParser(description="Rental listings image viewer")
    parser.add_argument("--port", type=int, default=8080, help="Port to run server on")
    parser.add_argument("--host", default="127.0.0.1", help="Host to bind to")
    parser.add_argument(
        "--listing",
        help="Open directly to a specific listing ID",
    )

    args = parser.parse_args()

    print(f"\n{'=' * 60}")
    print("Rental Listings Image Viewer")
    print(f"{'=' * 60}")
    print(f"Server starting on http://{args.host}:{args.port}")
    print("\nFor SSH access, forward the port:")
    print(f"  ssh -L {args.port}:localhost:{args.port} user@host")
    print(f"\nThen open: http://localhost:{args.port}")
    print(f"{'=' * 60}\n")

    app.run(host=args.host, port=args.port, debug=False)


if __name__ == "__main__":
    main()
