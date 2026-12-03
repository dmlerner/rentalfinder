#!/usr/bin/env python3
"""Discover zip codes for a user using Claude + web search.

Usage:
    python scripts/discover_zips.py --user kim
    python scripts/discover_zips.py --all
    python scripts/discover_zips.py --user kim --dry-run
    python scripts/discover_zips.py --user kim --description "override description"
"""

import argparse
import json
import logging
import sys

from src.database import ListingDatabase
from src.pipeline.zip_discovery import discover_zip_codes, discover_zip_codes_parallel
from src.user_config import list_users, load_user_config

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger(__name__)


def _get_user_info(user_id, db, description_override=None):
    """Load user config and description, return dict for discovery."""
    config = load_user_config(user_id)
    description = description_override or db.get_user_description(user_id)
    if not description:
        return None, config
    return {
        "user_id": user_id,
        "description": description,
        "listing_mode": config.listing_mode,
        "budget_max": config.budget_max,
        "commute_destinations": config.commute_destinations,
        "search_areas": config.search_areas,
    }, config


def _print_result(user_id, config, result):
    """Print discovery results for a user."""
    print(f"\n=== Results for {config.name}: {len(result['zip_codes'])} zip codes ===\n")
    for detail in result["details"]:
        print(f"  {detail['zip']}  {detail.get('area', '?'):20s}  {detail.get('reasoning', '')}")
    print(f"\nSummary: {result['summary']}")


def main():
    parser = argparse.ArgumentParser(description="Discover zip codes for a user")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--user", help="User ID (e.g., dana, kim, alex)")
    group.add_argument("--all", action="store_true", help="Run for all users in parallel")
    parser.add_argument("--dry-run", action="store_true", help="Show results without saving to DB")
    parser.add_argument("--description", help="Override the user description from DB (single user only)")
    args = parser.parse_args()

    if args.description and args.all:
        parser.error("--description can only be used with --user, not --all")

    db = ListingDatabase()

    if args.all:
        # Parallel mode: discover for all users at once
        user_ids = list_users()
        users = []
        configs = {}
        for uid in user_ids:
            info, config = _get_user_info(uid, db)
            configs[uid] = config
            if info is None:
                print(f"WARNING: No description for '{uid}', skipping")
                continue
            users.append(info)
            print(f"  {uid}: {config.listing_mode}, ${config.budget_max:,}")

        if not users:
            print("ERROR: No users with descriptions found.")
            sys.exit(1)

        print(f"\nDiscovering zip codes for {len(users)} users in parallel...")
        results = discover_zip_codes_parallel(users)

        for uid in user_ids:
            if uid not in results:
                continue
            result = results[uid]
            _print_result(uid, configs[uid], result)

            if not args.dry_run:
                db.save_user_zip_codes(uid, result["zip_codes"])
                print(f"Saved {len(result['zip_codes'])} zip codes for {uid}")
            else:
                print(f"[DRY RUN] Would save: {json.dumps(result['zip_codes'])}")

    else:
        # Single user mode
        info, config = _get_user_info(args.user, db, args.description)
        if info is None:
            print(f"ERROR: No description found for user '{args.user}'.")
            print("Set one in the Google Sheet Config tab ('Search Description' row)")
            print("or pass --description 'your description here'")
            sys.exit(1)

        print(f"\n=== Zip Code Discovery for {config.name} ===")
        print(f"Mode: {config.listing_mode}")
        print(f"Budget: ${config.budget_max:,}")
        print(f"Description: {info['description'][:200]}...")
        print()

        result = discover_zip_codes(
            description=info["description"],
            listing_mode=config.listing_mode,
            budget_max=config.budget_max,
            commute_destinations=config.commute_destinations,
            search_areas=config.search_areas,
        )

        _print_result(args.user, config, result)

        if not args.dry_run:
            db.save_user_zip_codes(args.user, result["zip_codes"])
            if args.description:
                db.save_user_description(args.user, args.description)
            print(f"\nSaved {len(result['zip_codes'])} zip codes to database for {args.user}")
        else:
            print(f"\n[DRY RUN] Would save: {json.dumps(result['zip_codes'])}")


if __name__ == "__main__":
    main()
