# tests/unit/test_drive_client.py
from unittest.mock import Mock, patch


def test_drive_client_creates_subfolder():
    """DriveClient should create a subfolder for a listing."""
    with patch(
        "src.drive_client.service_account.Credentials.from_service_account_file"
    ) as mock_creds, patch("src.drive_client.build") as mock_build:
        mock_creds.return_value = Mock()
        mock_service = Mock()
        mock_build.return_value = mock_service

        # Mock the list call (check if folder exists) - return empty
        mock_service.files().list().execute.return_value = {"files": []}

        # Mock the create call
        mock_service.files().create().execute.return_value = {
            "id": "new-folder-id",
            "webViewLink": "https://drive.google.com/drive/folders/new-folder-id",
        }

        from src.drive_client import DriveClient

        client = DriveClient("parent-folder-id", "fake-creds.json")
        folder_url = client.create_listing_folder("123-main-st")

        assert folder_url == "https://drive.google.com/drive/folders/new-folder-id"


def test_drive_client_uploads_image():
    """DriveClient should upload an image to a folder."""
    with patch(
        "src.drive_client.service_account.Credentials.from_service_account_file"
    ) as mock_creds, patch("src.drive_client.build") as mock_build:
        mock_creds.return_value = Mock()
        mock_service = Mock()
        mock_build.return_value = mock_service
        mock_service.files().create().execute.return_value = {
            "id": "image-file-id",
            "webViewLink": "https://drive.google.com/file/d/image-file-id",
        }

        from src.drive_client import DriveClient

        client = DriveClient("parent-folder-id", "fake-creds.json")

        image_data = b"fake image bytes"
        file_id = client.upload_image("folder-id", "photo1.jpg", image_data)

        assert file_id == "image-file-id"


def test_drive_client_returns_existing_folder():
    """DriveClient should return existing folder URL if folder already exists."""
    with patch(
        "src.drive_client.service_account.Credentials.from_service_account_file"
    ) as mock_creds:
        with patch("src.drive_client.build") as mock_build:
            mock_creds.return_value = Mock()
            mock_service = Mock()
            mock_build.return_value = mock_service

            # Mock the list call - folder already exists
            mock_service.files().list().execute.return_value = {
                "files": [
                    {
                        "id": "existing-folder-id",
                        "webViewLink": "https://drive.google.com/drive/folders/existing-folder-id",
                    }
                ]
            }

            from src.drive_client import DriveClient

            client = DriveClient("parent-folder-id", "fake-creds.json")
            folder_url = client.create_listing_folder("123-main-st")

            assert (
                folder_url
                == "https://drive.google.com/drive/folders/existing-folder-id"
            )
            # Verify create was NOT called since folder exists
            mock_service.files().create.assert_not_called()


def test_drive_client_sanitizes_folder_name():
    """DriveClient should sanitize folder names to be safe."""
    with patch(
        "src.drive_client.service_account.Credentials.from_service_account_file"
    ) as mock_creds, patch("src.drive_client.build") as mock_build:
        mock_creds.return_value = Mock()
        mock_service = Mock()
        mock_build.return_value = mock_service

        from src.drive_client import DriveClient

        client = DriveClient("parent-folder-id", "fake-creds.json")

        # Test sanitization
        assert (
            client._sanitize_folder_name("123 Main St, Apt #5")
            == "123 Main St Apt 5"
        )
        assert len(client._sanitize_folder_name("a" * 200)) == 100  # Truncation


def test_drive_client_gets_folder_id_by_name():
    """DriveClient should find folder ID by listing address."""
    with patch(
        "src.drive_client.service_account.Credentials.from_service_account_file"
    ) as mock_creds, patch("src.drive_client.build") as mock_build:
        mock_creds.return_value = Mock()
        mock_service = Mock()
        mock_build.return_value = mock_service

        mock_service.files().list().execute.return_value = {
            "files": [{"id": "found-folder-id"}]
        }

        from src.drive_client import DriveClient

        client = DriveClient("parent-folder-id", "fake-creds.json")
        folder_id = client.get_folder_id_by_name("123-main-st")

        assert folder_id == "found-folder-id"


def test_drive_client_folder_has_images():
    """DriveClient should check if a folder has images."""
    with patch(
        "src.drive_client.service_account.Credentials.from_service_account_file"
    ) as mock_creds, patch("src.drive_client.build") as mock_build:
        mock_creds.return_value = Mock()
        mock_service = Mock()
        mock_build.return_value = mock_service

        # First call: get_folder_id_by_name finds folder
        # Second call: list_images_in_folder finds images
        mock_service.files().list().execute.side_effect = [
            {"files": [{"id": "folder-id"}]},  # Folder exists
            {"files": [{"id": "img1", "name": "photo1.jpg"}]},  # Has images
        ]

        from src.drive_client import DriveClient

        client = DriveClient("parent-folder-id", "fake-creds.json")
        has_images = client.folder_has_images("123-main-st")

        assert has_images is True
