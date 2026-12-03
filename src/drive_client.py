"""Google Drive client for uploading listing images."""

import io
import re

from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseUpload

SCOPES = ["https://www.googleapis.com/auth/drive"]


class DriveClient:
    def __init__(self, parent_folder_id: str, credentials_path: str):
        self.parent_folder_id = parent_folder_id
        creds = service_account.Credentials.from_service_account_file(
            credentials_path, scopes=SCOPES
        )
        self.service = build("drive", "v3", credentials=creds)

    def _sanitize_folder_name(self, name: str) -> str:
        """Make a safe folder name from address."""
        safe = re.sub(r"[^\w\s-]", "", name)
        return safe[:100]  # Truncate to reasonable length

    def create_listing_folder(self, listing_address: str) -> str:
        """Create a subfolder for a listing. Returns folder web URL."""
        folder_name = self._sanitize_folder_name(listing_address)

        # Check if folder already exists
        query = f"'{self.parent_folder_id}' in parents and name='{folder_name}' and mimeType='application/vnd.google-apps.folder' and trashed=false"
        results = (
            self.service.files()
            .list(q=query, fields="files(id, webViewLink)")
            .execute()
        )
        existing = results.get("files", [])

        if existing:
            return existing[0].get("webViewLink")

        # Create new folder
        folder_metadata = {
            "name": folder_name,
            "mimeType": "application/vnd.google-apps.folder",
            "parents": [self.parent_folder_id],
        }
        folder = (
            self.service.files()
            .create(body=folder_metadata, fields="id, webViewLink")
            .execute()
        )

        return folder.get("webViewLink")

    def get_folder_id_by_name(self, listing_address: str) -> str | None:
        """Get folder ID for a listing address."""
        folder_name = self._sanitize_folder_name(listing_address)
        query = f"'{self.parent_folder_id}' in parents and name='{folder_name}' and mimeType='application/vnd.google-apps.folder' and trashed=false"
        results = self.service.files().list(q=query, fields="files(id)").execute()
        existing = results.get("files", [])
        return existing[0]["id"] if existing else None

    def upload_image(self, folder_id: str, filename: str, image_data: bytes) -> str:
        """Upload an image to a folder. Returns file ID."""
        # Determine mime type
        ext = filename.lower().split(".")[-1]
        mime_types = {
            "jpg": "image/jpeg",
            "jpeg": "image/jpeg",
            "png": "image/png",
            "gif": "image/gif",
            "webp": "image/webp",
        }
        mime_type = mime_types.get(ext, "image/jpeg")

        file_metadata = {"name": filename, "parents": [folder_id]}

        media = MediaIoBaseUpload(
            io.BytesIO(image_data), mimetype=mime_type, resumable=True
        )

        file = (
            self.service.files()
            .create(body=file_metadata, media_body=media, fields="id, webViewLink")
            .execute()
        )

        return file.get("id")

    def list_images_in_folder(self, folder_id: str) -> list[str]:
        """List all image file IDs in a folder."""
        query = (
            f"'{folder_id}' in parents and mimeType contains 'image/' and trashed=false"
        )
        results = self.service.files().list(q=query, fields="files(id, name)").execute()
        return [f["id"] for f in results.get("files", [])]

    def folder_has_images(self, listing_address: str) -> bool:
        """Check if a listing folder already has images."""
        folder_id = self.get_folder_id_by_name(listing_address)
        if not folder_id:
            return False
        return len(self.list_images_in_folder(folder_id)) > 0
