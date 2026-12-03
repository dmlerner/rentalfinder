# tests/unit/test_image_downloader.py
from unittest.mock import AsyncMock, Mock, patch

import pytest


class AsyncContextManagerMock:
    """Helper for mocking async context managers."""

    def __init__(self, return_value):
        self.return_value = return_value

    async def __aenter__(self):
        return self.return_value

    async def __aexit__(self, *args):
        pass


@pytest.mark.asyncio
async def test_download_images_success():
    """ImageDownloader should download multiple images."""
    with patch("src.image_downloader.aiohttp.ClientSession") as mock_session_class:
        # Create mock response
        mock_response = AsyncMock()
        mock_response.status = 200
        mock_response.read = AsyncMock(return_value=b"fake image data")

        # Create mock session
        mock_session = AsyncMock()
        mock_session.get = Mock(return_value=AsyncContextManagerMock(mock_response))

        # Make ClientSession return our mock session
        mock_session_class.return_value = AsyncContextManagerMock(mock_session)

        from src.image_downloader import ImageDownloader

        downloader = ImageDownloader()

        image_urls = ["http://example.com/img1.jpg", "http://example.com/img2.jpg"]
        images = await downloader.download_images(image_urls)

        assert len(images) == 2
        assert all(img == b"fake image data" for img in images)


@pytest.mark.asyncio
async def test_download_images_handles_failure():
    """ImageDownloader should handle failed downloads gracefully."""
    with patch("src.image_downloader.aiohttp.ClientSession") as mock_session_class:
        # Create mock response with 404
        mock_response = AsyncMock()
        mock_response.status = 404
        mock_response.read = AsyncMock(return_value=b"")

        # Create mock session
        mock_session = AsyncMock()
        mock_session.get = Mock(return_value=AsyncContextManagerMock(mock_response))

        # Make ClientSession return our mock session
        mock_session_class.return_value = AsyncContextManagerMock(mock_session)

        from src.image_downloader import ImageDownloader

        downloader = ImageDownloader()

        image_urls = ["http://example.com/notfound.jpg"]
        images = await downloader.download_images(image_urls)

        assert len(images) == 0  # Failed downloads are skipped


@pytest.mark.asyncio
async def test_download_images_with_filenames():
    """ImageDownloader should return images with generated filenames."""
    with patch("src.image_downloader.aiohttp.ClientSession") as mock_session_class:
        # Create mock response
        mock_response = AsyncMock()
        mock_response.status = 200
        mock_response.read = AsyncMock(return_value=b"fake image data")

        # Create mock session
        mock_session = AsyncMock()
        mock_session.get = Mock(return_value=AsyncContextManagerMock(mock_response))

        # Make ClientSession return our mock session
        mock_session_class.return_value = AsyncContextManagerMock(mock_session)

        from src.image_downloader import ImageDownloader

        downloader = ImageDownloader()

        image_urls = ["http://example.com/img1.jpg", "http://example.com/img2.jpg"]
        results = await downloader.download_images_with_filenames(image_urls)

        assert len(results) == 2
        assert results[0][0] == "photo_001.jpg"
        assert results[1][0] == "photo_002.jpg"
        assert results[0][1] == b"fake image data"
