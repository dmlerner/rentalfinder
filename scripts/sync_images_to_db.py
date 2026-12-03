#!/usr/bin/env python3
"""Sync Drive image folder URLs to database.

Run this periodically (e.g., via cron) to update drive_folder_url in the DB
after Insync syncs local image folders to Google Drive.

Usage:
    # One-shot: check and update if ready
    python scripts/sync_images_to_db.py

    # Cron job (every 5 minutes):
    */5 * * * * cd /path/to/rentalfinder && .venv/bin/python scripts/sync_images_to_db.py >> logs/sync_images.log 2>&1

    # Install cron job:
    python scripts/sync_images_to_db.py --install-cron

    # Remove cron job:
    python scripts/sync_images_to_db.py --remove-cron
"""

import argparse
import subprocess
import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from config import get_config
from src.pipeline.images.db_linker import update_db_drive_links


def get_local_folder_count(images_dir: Path) -> int:
    """Count local image folders."""
    if not images_dir.exists():
        return 0
    return len([p for p in images_dir.iterdir() if p.is_dir()])


def get_drive_folder_count(credentials_path: str, folder_name: str = "images") -> int:
    """Count folders in Drive images folder."""
    from google.oauth2 import service_account
    from googleapiclient.discovery import build

    creds = service_account.Credentials.from_service_account_file(
        credentials_path,
        scopes=["https://www.googleapis.com/auth/drive.readonly"],
    )
    drive = build("drive", "v3", credentials=creds)

    # Find images folder
    results = (
        drive.files()
        .list(
            q=f"name='{folder_name}' and mimeType='application/vnd.google-apps.folder'",
            fields="files(id)",
        )
        .execute()
    )

    if not results.get("files"):
        return 0

    parent_id = results["files"][0]["id"]

    # Count subfolders (paginate for accuracy)
    count = 0
    page_token = None
    while True:
        results = (
            drive.files()
            .list(
                q=f"'{parent_id}' in parents and mimeType='application/vnd.google-apps.folder'",
                fields="nextPageToken, files(id)",
                pageSize=1000,
                pageToken=page_token,
            )
            .execute()
        )
        count += len(results.get("files", []))
        page_token = results.get("nextPageToken")
        if not page_token:
            break

    return count


def get_pending_count(db_path: str) -> int:
    """Count listings with image_urls but no drive_folder_url."""
    import sqlite3

    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    cursor.execute("""
        SELECT COUNT(*) FROM listings
        WHERE image_urls IS NOT NULL
        AND image_urls != ''
        AND (drive_folder_url IS NULL OR drive_folder_url = '')
    """)
    count = cursor.fetchone()[0]
    conn.close()
    return count


def install_cron():
    """Install cron job to run every 5 minutes."""
    project_dir = Path(__file__).parent.parent.absolute()
    script_path = Path(__file__).absolute()
    log_dir = project_dir / "logs"
    log_dir.mkdir(exist_ok=True)

    cron_line = (
        f"*/5 * * * * cd {project_dir} && "
        f".venv/bin/python {script_path} "
        f">> {log_dir}/sync_images.log 2>&1"
    )

    # Get current crontab
    result = subprocess.run(["crontab", "-l"], capture_output=True, text=True)
    current_crontab = result.stdout if result.returncode == 0 else ""

    # Check if already installed
    if "sync_images_to_db.py" in current_crontab:
        print("Cron job already installed")
        return

    # Add new line
    new_crontab = current_crontab.rstrip() + "\n" + cron_line + "\n"

    # Install
    process = subprocess.Popen(["crontab", "-"], stdin=subprocess.PIPE, text=True)
    process.communicate(input=new_crontab)

    if process.returncode == 0:
        print(f"Installed cron job: {cron_line}")
    else:
        print("Failed to install cron job")
        sys.exit(1)


def remove_cron():
    """Remove the sync_images cron job."""
    result = subprocess.run(["crontab", "-l"], capture_output=True, text=True)
    if result.returncode != 0:
        print("No crontab found")
        return

    lines = result.stdout.strip().split("\n")
    new_lines = [l for l in lines if "sync_images_to_db.py" not in l]

    if len(new_lines) == len(lines):
        print("Cron job not found")
        return

    new_crontab = "\n".join(new_lines) + "\n" if new_lines else ""

    process = subprocess.Popen(["crontab", "-"], stdin=subprocess.PIPE, text=True)
    process.communicate(input=new_crontab)

    if process.returncode == 0:
        print("Removed sync_images cron job")
    else:
        print("Failed to remove cron job")
        sys.exit(1)


def main():
    parser = argparse.ArgumentParser(description="Sync Drive image URLs to database")
    parser.add_argument("--install-cron", action="store_true", help="Install cron job")
    parser.add_argument("--remove-cron", action="store_true", help="Remove cron job")
    parser.add_argument("--status", action="store_true", help="Show sync status")
    parser.add_argument("--force", action="store_true", help="Run update even if counts don't match")
    args = parser.parse_args()

    if args.install_cron:
        install_cron()
        return

    if args.remove_cron:
        remove_cron()
        return

    config = get_config()
    project_dir = Path(__file__).parent.parent
    images_dir = project_dir / "images"
    db_path = str(project_dir / "listings.db")

    local_count = get_local_folder_count(images_dir)
    drive_count = get_drive_folder_count(config.google_credentials_path)
    pending = get_pending_count(db_path)

    if args.status:
        print(f"Local folders:  {local_count}")
        print(f"Drive folders:  {drive_count}")
        print(f"Pending links:  {pending}")
        print(f"Sync progress:  {drive_count}/{local_count} ({100*drive_count/local_count:.1f}%)" if local_count else "N/A")
        return

    # Only run update if there's work to do
    if pending == 0:
        print(f"[sync_images] No pending links - disabling cron")
        remove_cron()
        return

    # Run update
    print(f"[sync_images] Local: {local_count}, Drive: {drive_count}, Pending: {pending}")

    stats = update_db_drive_links(
        db_path=db_path,
        credentials_path=config.google_credentials_path,
        images_folder_name="images",
    )

    print(f"[sync_images] Updated {stats['updated']} drive folder URLs")

    # Check if we should disable cron (all synced)
    new_pending = get_pending_count(db_path)
    if new_pending == 0:
        print("[sync_images] All synced - disabling cron")
        remove_cron()


if __name__ == "__main__":
    main()
