# tests/unit/test_image_cache.py
"""Tests for ImageCache - tracks downloaded images to avoid re-downloading."""

import tempfile
from pathlib import Path


class TestImageCache:
    """Test ImageCache functionality."""

    def test_image_cache_tracks_downloads(self):
        """ImageCache should track which images have been downloaded."""
        from src.cache.image_cache import ImageCache

        with tempfile.TemporaryDirectory() as tmpdir:
            cache = ImageCache(tmpdir)
            cache.mark_downloaded(
                "listing_123", "http://example.com/img.jpg", "/local/path.jpg"
            )
            assert cache.is_downloaded("listing_123", "http://example.com/img.jpg")
            assert (
                cache.get_local_path("listing_123", "http://example.com/img.jpg")
                == "/local/path.jpg"
            )

    def test_image_cache_returns_false_for_unknown_images(self):
        """ImageCache should return False for images not downloaded."""
        from src.cache.image_cache import ImageCache

        with tempfile.TemporaryDirectory() as tmpdir:
            cache = ImageCache(tmpdir)
            assert not cache.is_downloaded("listing_123", "http://example.com/img.jpg")
            assert (
                cache.get_local_path("listing_123", "http://example.com/img.jpg")
                is None
            )

    def test_image_cache_tracks_multiple_images_per_listing(self):
        """ImageCache should track multiple images per listing."""
        from src.cache.image_cache import ImageCache

        with tempfile.TemporaryDirectory() as tmpdir:
            cache = ImageCache(tmpdir)
            cache.mark_downloaded(
                "listing_123", "http://example.com/img1.jpg", "/local/img1.jpg"
            )
            cache.mark_downloaded(
                "listing_123", "http://example.com/img2.jpg", "/local/img2.jpg"
            )

            assert cache.is_downloaded("listing_123", "http://example.com/img1.jpg")
            assert cache.is_downloaded("listing_123", "http://example.com/img2.jpg")
            assert (
                cache.get_local_path("listing_123", "http://example.com/img1.jpg")
                == "/local/img1.jpg"
            )
            assert (
                cache.get_local_path("listing_123", "http://example.com/img2.jpg")
                == "/local/img2.jpg"
            )

    def test_image_cache_separates_listings(self):
        """ImageCache should keep images separate by listing_id."""
        from src.cache.image_cache import ImageCache

        with tempfile.TemporaryDirectory() as tmpdir:
            cache = ImageCache(tmpdir)
            # Same URL for different listings
            cache.mark_downloaded(
                "listing_1", "http://example.com/img.jpg", "/local/path1.jpg"
            )

            # Should not find it under different listing
            assert not cache.is_downloaded("listing_2", "http://example.com/img.jpg")
            assert (
                cache.get_local_path("listing_2", "http://example.com/img.jpg") is None
            )

    def test_image_cache_persists_across_instances(self):
        """ImageCache should persist data to disk."""
        from src.cache.image_cache import ImageCache

        with tempfile.TemporaryDirectory() as tmpdir:
            # First instance
            cache1 = ImageCache(tmpdir)
            cache1.mark_downloaded(
                "listing_123", "http://example.com/img.jpg", "/local/path.jpg"
            )

            # Second instance should see the same data
            cache2 = ImageCache(tmpdir)
            assert cache2.is_downloaded("listing_123", "http://example.com/img.jpg")
            assert (
                cache2.get_local_path("listing_123", "http://example.com/img.jpg")
                == "/local/path.jpg"
            )

    def test_image_cache_get_all_for_listing(self):
        """ImageCache should return all downloaded images for a listing."""
        from src.cache.image_cache import ImageCache

        with tempfile.TemporaryDirectory() as tmpdir:
            cache = ImageCache(tmpdir)
            cache.mark_downloaded(
                "listing_123", "http://example.com/img1.jpg", "/local/img1.jpg"
            )
            cache.mark_downloaded(
                "listing_123", "http://example.com/img2.jpg", "/local/img2.jpg"
            )
            cache.mark_downloaded(
                "listing_456", "http://example.com/other.jpg", "/local/other.jpg"
            )

            images = cache.get_all_for_listing("listing_123")
            assert len(images) == 2
            assert ("http://example.com/img1.jpg", "/local/img1.jpg") in images
            assert ("http://example.com/img2.jpg", "/local/img2.jpg") in images

    def test_image_cache_creates_directory(self):
        """ImageCache should create cache directory if it doesn't exist."""
        from src.cache.image_cache import ImageCache

        with tempfile.TemporaryDirectory() as tmpdir:
            cache_dir = Path(tmpdir) / "subdir" / "image_cache"
            cache = ImageCache(cache_dir)
            cache.mark_downloaded(
                "listing_123", "http://example.com/img.jpg", "/local/path.jpg"
            )

            assert cache_dir.exists()
            assert cache.is_downloaded("listing_123", "http://example.com/img.jpg")

    def test_image_cache_handles_special_characters_in_url(self):
        """ImageCache should handle URLs with special characters."""
        from src.cache.image_cache import ImageCache

        with tempfile.TemporaryDirectory() as tmpdir:
            cache = ImageCache(tmpdir)
            url_with_params = "http://example.com/img.jpg?size=large&format=webp"
            cache.mark_downloaded("listing_123", url_with_params, "/local/path.jpg")

            assert cache.is_downloaded("listing_123", url_with_params)
            assert (
                cache.get_local_path("listing_123", url_with_params)
                == "/local/path.jpg"
            )

    def test_image_cache_clear_listing(self):
        """ImageCache should allow clearing all images for a listing."""
        from src.cache.image_cache import ImageCache

        with tempfile.TemporaryDirectory() as tmpdir:
            cache = ImageCache(tmpdir)
            cache.mark_downloaded(
                "listing_123", "http://example.com/img1.jpg", "/local/img1.jpg"
            )
            cache.mark_downloaded(
                "listing_123", "http://example.com/img2.jpg", "/local/img2.jpg"
            )
            cache.mark_downloaded(
                "listing_456", "http://example.com/other.jpg", "/local/other.jpg"
            )

            cache.clear_listing("listing_123")

            assert not cache.is_downloaded("listing_123", "http://example.com/img1.jpg")
            assert not cache.is_downloaded("listing_123", "http://example.com/img2.jpg")
            # Other listing should be unaffected
            assert cache.is_downloaded("listing_456", "http://example.com/other.jpg")


class TestImageCacheDownloaderIntegration:
    """Test ImageCache integration with downloader."""

    def test_downloader_skips_cached_images(self):
        """Downloader should skip images already in cache."""
        from unittest.mock import patch

        from src.cache.image_cache import ImageCache
        from src.pipeline.images.downloader import download_listing_images

        with tempfile.TemporaryDirectory() as tmpdir:
            images_dir = Path(tmpdir) / "images"
            cache_dir = Path(tmpdir) / "cache"
            cache = ImageCache(cache_dir)

            # Pre-mark an image as downloaded
            listing_id = "123 Main St, Springfield"
            cache.mark_downloaded(
                listing_id,
                "http://example.com/img1.jpg",
                str(images_dir / listing_id / "image_1.jpg"),
            )

            listings = [
                {
                    "address": "123 Main St",
                    "city": "Springfield",
                    "image_urls": "http://example.com/img1.jpg,http://example.com/img2.jpg",
                }
            ]

            # Mock the actual download to track which URLs are downloaded
            downloaded_urls = []
            original_download = None

            def mock_download(url, path, timeout=15):
                downloaded_urls.append(url)
                path.write_bytes(b"fake image data")
                return True

            with patch(
                "src.pipeline.images.downloader._download_image",
                side_effect=mock_download,
            ):
                stats = download_listing_images(
                    listings,
                    images_dir,
                    image_cache=cache,
                )

            # Only img2.jpg should have been downloaded (img1.jpg was cached)
            assert "http://example.com/img1.jpg" not in downloaded_urls
            assert "http://example.com/img2.jpg" in downloaded_urls

    def test_downloader_marks_downloaded_images_in_cache(self):
        """Downloader should mark successfully downloaded images in cache."""
        from unittest.mock import patch

        from src.cache.image_cache import ImageCache
        from src.pipeline.images.downloader import download_listing_images

        with tempfile.TemporaryDirectory() as tmpdir:
            images_dir = Path(tmpdir) / "images"
            cache_dir = Path(tmpdir) / "cache"
            cache = ImageCache(cache_dir)

            listings = [
                {
                    "address": "123 Main St",
                    "city": "Springfield",
                    "image_urls": "http://example.com/img1.jpg",
                }
            ]

            def mock_download(url, path, timeout=15):
                path.write_bytes(b"fake image data")
                return True

            with patch(
                "src.pipeline.images.downloader._download_image",
                side_effect=mock_download,
            ):
                download_listing_images(
                    listings,
                    images_dir,
                    image_cache=cache,
                )

            # Image should now be in cache
            listing_id = "123 Main St, Springfield"
            assert cache.is_downloaded(listing_id, "http://example.com/img1.jpg")

    def test_downloader_works_without_cache(self):
        """Downloader should work fine when no cache is provided."""
        from unittest.mock import patch

        from src.pipeline.images.downloader import download_listing_images

        with tempfile.TemporaryDirectory() as tmpdir:
            images_dir = Path(tmpdir) / "images"

            listings = [
                {
                    "address": "123 Main St",
                    "city": "Springfield",
                    "image_urls": "http://example.com/img1.jpg",
                }
            ]

            def mock_download(url, path, timeout=15):
                path.write_bytes(b"fake image data")
                return True

            with patch(
                "src.pipeline.images.downloader._download_image",
                side_effect=mock_download,
            ):
                stats = download_listing_images(listings, images_dir)

            assert stats["downloaded"] == 1
            assert stats["images_downloaded"] == 1
