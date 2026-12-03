#!/usr/bin/env python3
"""Run this after Insync syncs images to update sheet with folder links."""
import re

from google.oauth2 import service_account
from googleapiclient.discovery import build

from config import get_config

config = get_config()
creds = service_account.Credentials.from_service_account_file(
    config.google_credentials_path,
    scopes=['https://www.googleapis.com/auth/drive.readonly', 'https://www.googleapis.com/auth/spreadsheets'])
drive = build('drive', 'v3', credentials=creds)
sheets = build('sheets', 'v4', credentials=creds)

# Find images folder
results = drive.files().list(
    q="name='images' and mimeType='application/vnd.google-apps.folder'",
    fields="files(id)"
).execute()
if not results.get('files'):
    print("images folder not found in Drive yet. Wait for Insync to sync.")
    exit(1)

parent_id = results['files'][0]['id']
print(f"Found images folder: {parent_id}")

# Get all subfolders
results = drive.files().list(
    q=f"'{parent_id}' in parents and mimeType='application/vnd.google-apps.folder'",
    fields="files(id, name, webViewLink)",
    pageSize=500
).execute()
folders = {f['name']: f['webViewLink'] for f in results.get('files', [])}
print(f"Found {len(folders)} listing subfolders")

# Get sheet data
result = sheets.spreadsheets().values().get(spreadsheetId=config.sheet_id, range='A:ZZ').execute()
values = result.get('values', [])

updates = []
for row_num, row in enumerate(values[1:], start=2):
    if len(row) < 5:
        continue
    address = row[0]
    if address.startswith('=HYPERLINK'):
        match = re.search(r',\s*"([^"]+)"\)', address)
        address = match.group(1) if match else address
    city = row[4] if len(row) > 4 else ''
    folder_name = re.sub(r'[<>:"/\\|?*]', '', f"{address}, {city}" if city else address)[:100]

    if folder_name in folders:
        updates.append({'range': f'S{row_num}', 'values': [[f'=HYPERLINK("{folders[folder_name]}", "📁")']]})

if updates:
    sheets.spreadsheets().values().batchUpdate(
        spreadsheetId=config.sheet_id,
        body={'valueInputOption': 'USER_ENTERED', 'data': updates}
    ).execute()
    print(f"Updated {len(updates)} cells with folder links")
else:
    print("No matches found")
