#!/usr/bin/env python3
"""Initialize or update Config sheet for a user.

Usage:
    python scripts/init_config_sheet.py dana
    python scripts/init_config_sheet.py kim
    python scripts/init_config_sheet.py --all
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import argparse

from config import get_config
from src.config_sheet import get_config_tab_name, write_config_to_sheet
from src.user_config import _load_user_config_from_yaml, list_users, load_user_config


def main():
    parser = argparse.ArgumentParser(description="Initialize Config sheet for users")
    parser.add_argument("user_id", nargs="?", help="User ID (e.g., dana, kim)")
    parser.add_argument("--all", action="store_true", help="Initialize for all users")
    parser.add_argument(
        "--from-yaml",
        action="store_true",
        help="Bootstrap from the user's YAML, skipping the DB/sheet merge cycle. "
             "Use after the YAML's source-of-truth values have drifted from the sheet.",
    )
    args = parser.parse_args()

    if not args.user_id and not args.all:
        parser.print_help()
        sys.exit(1)

    config = get_config()

    if args.all:
        users = list_users()
    else:
        users = [args.user_id]

    for user_id in users:
        print(f"\nInitializing Config sheet for {user_id}...")
        try:
            if args.from_yaml:
                user_config = _load_user_config_from_yaml(user_id)
            else:
                user_config = load_user_config(user_id)
            sheet_id = user_config.sheet_id or config.sheet_id

            config_tab_name = get_config_tab_name(user_id)
            write_config_to_sheet(
                spreadsheet_id=sheet_id,
                credentials_path=config.google_credentials_path,
                user_config=user_config,
                sheet_name=config_tab_name,
            )
            print(f"  Written to sheet: {sheet_id}")
            print(f"  Tab: {config_tab_name}")
            print("  Done!")
        except Exception as e:
            print(f"  ERROR: {e}")


if __name__ == "__main__":
    main()
