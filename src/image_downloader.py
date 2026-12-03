# src/image_downloader.py
"""Download images from listing URLs using aiohttp."""

import asyncio
import logging

import aiohttp

logger = logging.getLogger(__name__)


class ImageDownloader:
    def __init__(self, timeout_ms: int = 30000):
        self.timeout_ms = timeout_ms

    async def download_images(self, image_urls: list[str]) -> list[bytes]:
        """Download multiple images. Returns list of image bytes."""
        async with aiohttp.ClientSession() as session:
            tasks = [self._download_one(session, url) for url in image_urls]
            results = await asyncio.gather(*tasks, return_exceptions=True)

            images = []
            for i, result in enumerate(results):
                if isinstance(result, Exception):
                    logger.warning(f"Failed to download {image_urls[i]}: {result}")
                elif result:
                    images.append(result)
            return images

    async def _download_one(
        self, session: aiohttp.ClientSession, url: str
    ) -> bytes | None:
        """Download a single image."""
        try:
            async with session.get(
                url, timeout=aiohttp.ClientTimeout(total=30)
            ) as response:
                if response.status == 200:
                    return await response.read()
                else:
                    logger.warning(f"HTTP {response.status} for {url}")
                    return None
        except Exception as e:
            logger.warning(f"Error downloading {url}: {e}")
            return None

    async def download_images_with_filenames(
        self, image_urls: list[str]
    ) -> list[tuple[str, bytes]]:
        """Download images and return with generated filenames."""
        images = await self.download_images(image_urls)
        results = []
        for i, img_bytes in enumerate(images):
            # Generate filename based on index
            filename = f"photo_{i + 1:03d}.jpg"
            results.append((filename, img_bytes))
        return results
