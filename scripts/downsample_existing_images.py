"""One-time backfill: downsample existing on-disk listing images.

The downloader now writes images at <= 1024px long edge to cut Claude
vision tokens by ~3x per call. This script applies the same treatment
to images that were downloaded BEFORE that change, so re-analysis
(or first-time analysis on a cached listing) gets the same savings.

Idempotent: skips images already at or below the target size.

Usage:
    python scripts/downsample_existing_images.py [--dir images] [--dry-run]
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from PIL import Image

logging.basicConfig(level=logging.INFO, format="%(message)s")
log = logging.getLogger(__name__)

# Keep these aligned with src/pipeline/images/downloader.py.
_VISION_LONG_EDGE_PX = 1024
_JPEG_QUALITY = 85


def downsample_one(path: Path, dry_run: bool = False) -> tuple[bool, int, int]:
    """Returns (changed, bytes_before, bytes_after)."""
    try:
        before = path.stat().st_size
        img = Image.open(path)
        w, h = img.size
        long_edge = max(w, h)
        if long_edge <= _VISION_LONG_EDGE_PX:
            return False, before, before
        if dry_run:
            return True, before, before  # no actual write
        if img.mode not in ("RGB", "L"):
            img = img.convert("RGB")
        scale = _VISION_LONG_EDGE_PX / long_edge
        new_size = (int(w * scale), int(h * scale))
        img = img.resize(new_size, Image.Resampling.LANCZOS)
        img.save(path, format="JPEG", quality=_JPEG_QUALITY, optimize=True)
        after = path.stat().st_size
        return True, before, after
    except Exception as e:
        log.warning(f"Skip {path}: {e}")
        return False, 0, 0


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--dir", default="images", help="Root images dir")
    p.add_argument("--dry-run", action="store_true")
    args = p.parse_args()

    root = Path(args.dir)
    if not root.exists():
        log.error(f"Directory {root} not found")
        return 2

    images = list(root.rglob("*.jp*g")) + list(root.rglob("*.JPG")) + list(root.rglob("*.png"))
    log.info(f"Scanning {len(images)} images under {root}")

    changed = 0
    bytes_saved = 0
    for path in images:
        ok, before, after = downsample_one(path, dry_run=args.dry_run)
        if ok:
            changed += 1
            bytes_saved += before - after

    verb = "would resize" if args.dry_run else "resized"
    log.info(
        f"{verb} {changed} of {len(images)} images, "
        f"saved {bytes_saved / 1024 / 1024:.1f} MB"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
