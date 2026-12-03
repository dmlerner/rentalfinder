# src/weekly_pipeline.py
"""Main orchestrator for weekly rental recommendations pipeline.

This is a thin orchestrator that coordinates the pipeline phases:
1. Scraping (scraper_phase.py)
2. Detail fetching
3. Data enrichment (enrich_phase.py)
4. Image downloading (image_phase.py)
5. Analysis (claude_analysis_phase.py)
6. Sheet update (output_phase.py)
7. Email sending (output_phase.py)
"""

import logging
import sys
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from claudepool import PooledBackend, PoolMode
from config import get_config
from src.cache.manager import CacheManager
from src.claude_invoker import ClaudeInvoker
from src.config.refresher import ConfigRefresher
from src.config_sheet import (
    get_claude_prompts,
    get_config_tab_name,
    merge_config_from_sheet,
    read_config_from_sheet,
    write_config_to_sheet,
)
from src.data_quality import DataQualityError, check_listing_quality
from src.database import ListingDatabase as Database
from src.drive_client import DriveClient
from src.email_sender import EmailSender
from src.pipeline.checkpoint import (
    PHASES,
    PHASE_PRESETS,
    clear_checkpoint,
    get_resume_phase,
    get_status,
    mark_phase_complete,
    start_run,
)
from src.pipeline.claude_analysis_phase import run_claude_analysis
from src.pipeline.demographics_phase import enrich_demographics
from src.pipeline.enrich_phase import enrich_listings
from src.pipeline.image_phase import (
    download_listing_images,
    update_db_drive_links,
)
from src.pipeline.listing_helpers import (
    filter_eligible_listings,
    get_listing_folder_name,
)
from src.pipeline.output.sheet_builder import apply_sheet_formatting, build_sheet_rows
from src.pipeline.output_phase import send_email, verify_listing_freshness
from src.pipeline.phase_tracker import PhaseTracker

# Import pipeline phases
from src.pipeline.scraper_phase import scrape_all_sources
from src.pipeline.streaming_pipeline import run_streaming_pipeline
from src.pipeline.utilities_phase import run_utilities_extraction

# Import existing modules
from src.sent_tracker import SentTracker
from src.sheets import SheetsClient
from src.user_config import UserConfig, list_users, load_user_config

logger = logging.getLogger(__name__)


# Re-export for backwards compatibility (used by tests)
def _get_listing_folder_name(listing: dict) -> str:
    """Deprecated: use get_listing_folder_name from listing_helpers instead."""
    return get_listing_folder_name(listing)


class WeeklyPipeline:
    """Orchestrator for the weekly rental recommendations pipeline."""

    def __init__(
        self,
        user_id: str,
        test_mode: bool = False,
        max_spend: float | None = None,
        streaming: bool = True,
        zip_codes: list[str] | None = None,
        sold_only: bool = False,
    ):
        self.user_id = user_id
        self.test_mode = test_mode
        self.max_spend = max_spend  # API spend limit for scraping
        self.zip_codes = zip_codes  # Override default zip codes
        # Streaming mode: overlap scrape/enrich/claude phases for ~40% speedup
        # Streaming is incompatible with sold-only (sold is a single pass, not streamed).
        self.sold_only = sold_only
        self.streaming = streaming and not sold_only
        self.config = get_config()

        # Load user-specific config from YAML
        self.user_config = load_user_config(user_id)

        # Load and merge config from sheet (if Config tab exists)
        # This allows users to edit config directly in the spreadsheet
        # Each user has their own spreadsheet with a Config tab
        sheet_id = self.user_config.sheet_id or self.config.sheet_id
        config_tab_name = get_config_tab_name(user_id)
        try:
            sheet_config = read_config_from_sheet(
                sheet_id,
                self.config.google_credentials_path,
                sheet_name=config_tab_name,
            )
            if sheet_config:
                logger.info(
                    f"Loaded {len(sheet_config)} config values from Config sheet"
                )
                self.user_config = merge_config_from_sheet(
                    self.user_config, sheet_config
                )
                self.claude_prompts = get_claude_prompts(sheet_config)
            else:
                self.claude_prompts = get_claude_prompts({})
        except Exception as e:
            logger.debug(f"No Config sheet found, using YAML config only: {e}")
            self.claude_prompts = get_claude_prompts({})

        # Use user's search areas (possibly updated from sheet)
        self.target_cities = self.user_config.search_areas

        # Use user's sheet if specified, otherwise fall back to global config
        sheet_id = self.user_config.sheet_id or self.config.sheet_id
        self.sheets = SheetsClient(
            sheet_id, self.config.google_credentials_path, self.user_config.sheet_name
        )

        self.drive = DriveClient(
            self.config.drive_folder_id, self.config.google_credentials_path
        )
        # Image-analysis / utilities pool — Sonnet 4.6.
        # Sonnet is ~60% the per-token cost of Opus 4.7, and crucially does
        # NOT consume the separate Opus-only weekly cap (`seven_day_opus`
        # in /api/oauth/usage). That cap is the tightest constraint on this
        # account during heavy interactive Claude Code use, so moving the
        # pipeline's bulk work to Sonnet frees Opus for the user.
        # Quality impact for visual classification (yard size, kitchen,
        # scam patterns, exterior aesthetics) and keyword extraction
        # (utilities) is negligible — Opus's reasoning edge doesn't matter
        # for these tasks.
        self._claude_pool = PooledBackend(
            min_workers=3,
            max_workers=5,
            mode=PoolMode.HERMETIC,
            worker_config={
                "model": "claude-sonnet-4-6",
                "allowed_tools": "Read,Glob",
                "max_turns": 15,
                "cwd": str(Path(__file__).parent.parent),
                "timeout": 300,
            },
        )
        self.claude = ClaudeInvoker(backend=self._claude_pool, timeout_seconds=300)
        self.email = EmailSender(test_mode=test_mode)
        self.db = Database()

        # Initialize caching and tracking infrastructure for replayability
        self.cache = CacheManager()
        self.tracker = PhaseTracker(self.db.session)
        self.sent_tracker = SentTracker()
        self.run_id = datetime.now().strftime("%Y%m%d_%H%M%S")

        with open(self.config.google_maps_key_path) as f:
            self.maps_api_key = f.read().strip()

        self.errors: list[str] = []
        self.stats = {
            "listings_scraped": 0,
            "details_fetched": 0,
            "images_downloaded": 0,
            "claude_analyzed": 0,
            "scams_detected": 0,
            "email_sent": False,
        }


        # Load per-user zip codes from DB if not overridden by CLI.
        # Hard-fail policy: silent fallback to a generic default would scrape
        # the wrong area. If zips are missing, refuse to construct the pipeline.
        if self.zip_codes is None:
            db_zips = self.db.get_user_zip_codes(user_id)
            if db_zips:
                self.zip_codes = db_zips
                logger.info(f"Using {len(db_zips)} zip codes from DB for {user_id}")
            else:
                raise ValueError(
                    f"No zip codes configured for user {user_id!r}. "
                    f"Run `python scripts/discover_zips.py --user {user_id}` "
                    f"to populate them, or pass --zip-codes on the CLI."
                )
        if not self.zip_codes:
            raise ValueError(
                f"zip_codes resolved to empty for user {user_id!r}."
            )

        # Determine listing mode (rent / buy / sold)
        # --scrape-sold-only forces sold mode regardless of user config.
        self.listing_mode = "sold" if self.sold_only else self.user_config.listing_mode
        # Legacy alias kept for any downstream module that still reads for_rent.
        self.for_rent = self.listing_mode == "rent"
        # Sold lookback window (e.g. "3m") — only consulted when listing_mode='sold'.
        self.sold_lookback = self.user_config.sold_lookback or "3m"

        # Config refresher - re-reads config sheet every 5 minutes during long runs
        self.config_refresher = ConfigRefresher(
            user_config=self.user_config,
            sheet_id=sheet_id,
            credentials_path=self.config.google_credentials_path,
            user_id=user_id,
            refresh_interval_seconds=300,  # 5 minutes
            on_refresh=self._on_config_refresh,
        )

    def _on_config_refresh(self, updated_config: UserConfig) -> None:
        """Callback when config is refreshed from sheet."""
        self.user_config = updated_config
        self.claude.update_prompts(self.config_refresher.claude_prompts)
        self.target_cities = updated_config.search_areas
        logger.info("Config refreshed from sheet - updated preferences and prompts")

    def _maybe_refresh_config(self) -> None:
        """Check if config should be refreshed and do so if needed."""
        if self.config_refresher.should_refresh():
            self.config_refresher.refresh()

    def _refresh_config_sheet_with_defaults(self) -> None:
        """Re-render the Config tab end-to-end.

        Each pipeline run regenerates the Setting/Value/Default/Description
        rows. Any cells the user blanked out get repopulated with their
        factory default; the Default column is always up to date; and the
        green/red value-vs-default formatting is reapplied. Best-effort —
        a sheet-write failure must not fail the pipeline run.
        """
        try:
            sheet_id = self.user_config.sheet_id or self.config.sheet_id
            config_tab_name = get_config_tab_name(self.user_id)
            write_config_to_sheet(
                spreadsheet_id=sheet_id,
                credentials_path=self.config.google_credentials_path,
                user_config=self.user_config,
                sheet_name=config_tab_name,
            )
        except Exception as e:
            logger.warning(f"Could not refresh Config sheet defaults: {e}")

    def _save_config_to_db(self) -> None:
        """Save current config to database.

        Called at end of pipeline run to persist any config refreshes.
        """
        try:
            self.db.save_user_config(self.user_id, self.user_config)
            logger.info(f"Saved config to DB for {self.user_id}")
        except Exception as e:
            logger.warning(f"Failed to save config to DB for {self.user_id}: {e}")

    def _get_phase_methods(self) -> dict[str, Callable[[], None]]:
        """Return mapping of phase names to their methods."""
        return {
            "scrape": self._phase_scrape,
            "fetch_details": self._phase_fetch_details,
            "unit_import": self._phase_unit_import,
            "enrich": self._phase_enrich,
            "demographics": self._phase_demographics,
            "download_images": self._phase_download_images,
            "update_sheet_preview": self._phase_update_sheet_preview,
            "claude_analysis": self._phase_claude_analysis,
            "extract_utilities": self._phase_extract_utilities,
            "update_sheet": self._phase_update_sheet,
            "sold_comps": self._phase_sold_comps,
            "verify_freshness": self._phase_verify_freshness,
            "send_email": self._phase_send_email,
        }

    def _execute_phase(self, phase: str, method: Callable[[], None]) -> None:
        """Execute a single pipeline phase with error handling."""
        try:
            # Check if config should be refreshed from sheet
            self._maybe_refresh_config()

            phase_start = datetime.now()
            logger.info(f"Running phase: {phase}")
            method()
            phase_duration = datetime.now() - phase_start
            logger.info(f"Phase {phase} completed in {phase_duration}")
            mark_phase_complete(phase, self.stats.copy())
        except Exception as e:
            logger.error(f"Phase {phase} failed: {e}", exc_info=True)
            self.errors.append(f"Phase {phase}: {e}")
            self.email.send_error_alert(str(e), severity="FATAL")
            raise

    def run(self, from_phase: str | None = None, skip_email: bool = False,
            skip_phases: set[str] | None = None):
        """Run the pipeline with checkpoint support.

        Args:
            from_phase: Start from specific phase (None = auto-resume or fresh)
            skip_email: Skip email phase (useful for testing)
            skip_phases: Set of phase names to skip entirely
        """
        if skip_phases is None:
            skip_phases = set()
        if skip_email or self.test_mode:
            skip_phases.add("send_email")

        self._claude_pool.start()
        try:
            logger.info(
                f"Starting weekly pipeline (test_mode={self.test_mode}, streaming={self.streaming})"
            )
            if skip_phases:
                logger.info(f"Skipping phases: {', '.join(sorted(skip_phases))}")
            start_time = datetime.now()

            resume_phase = get_resume_phase(from_phase)
            if resume_phase:
                logger.info(f"Resuming from phase: {resume_phase}")
            else:
                clear_checkpoint()
                start_run()
                logger.info("Starting fresh run")

            # Streaming mode: run scrape/enrich/claude as overlapping pipeline
            # Fall back to sequential if any streaming-bundled phase is skipped
            streaming_phases = {"scrape", "enrich", "claude_analysis"}
            use_streaming = self.streaming and not resume_phase and not (skip_phases & streaming_phases)
            if use_streaming:
                self._run_streaming_phases()
                # Mark streaming phases as complete (scrape + the primary-mode
                # claude analysis. sold_comps and the catch-up claude pass run
                # in remaining_phases so newly-scraped sold listings get
                # analyzed in the same run.)
                for phase in [
                    "scrape",
                    "fetch_details",
                    "unit_import",
                    "enrich",
                    "claude_analysis",
                ]:
                    mark_phase_complete(phase, self.stats.copy())
                # Continue with remaining phases. Order matters: sold_comps
                # before download_images / claude_analysis so the newly-
                # scraped sold rows get images + analysis in this run too.
                # The second claude_analysis call is a no-op when the only
                # eligible work is sold (skip-already-analyzed logic protects
                # the primary listings done by streaming).
                # `update_sheet_preview` runs before the sold-comps claude
                # pass so the user can see the dataset (with primary-mode
                # Claude already done by streaming, sold awaiting Claude)
                # before that ~10-15min second Claude pass starts.
                remaining_phases = [
                    "sold_comps",
                    "demographics",
                    "download_images",
                    "update_sheet_preview",
                    "claude_analysis",
                    "extract_utilities",
                    "update_sheet",
                    "verify_freshness",
                    "send_email",
                ]
                phase_methods = self._get_phase_methods()
                for phase in remaining_phases:
                    if phase in skip_phases:
                        logger.info(f"Skipping phase: {phase}")
                        continue
                    self._execute_phase(phase, phase_methods[phase])
            else:
                # Standard sequential mode
                phase_methods = self._get_phase_methods()

                started = resume_phase is None
                for phase in PHASES:
                    if not started:
                        if phase == resume_phase:
                            started = True
                        else:
                            continue

                    if phase in skip_phases:
                        logger.info(f"Skipping phase: {phase}")
                        continue

                    self._execute_phase(phase, phase_methods[phase])

            duration = datetime.now() - start_time
            logger.info(f"Pipeline completed in {duration}. Stats: {self.stats}")
            clear_checkpoint()

            # Save final config to DB (replaces old YAML sync)
            self._save_config_to_db()

            # Re-render the Config tab so empty cells get refilled with their
            # factory defaults, the Default column is current, and the
            # green/red diff formatting is reapplied.
            self._refresh_config_sheet_with_defaults()

            if self.errors and self.stats["email_sent"]:
                error_summary = "\n".join(self.errors)
                self.email.send_error_alert(
                    f"Pipeline completed with errors:\n{error_summary}", severity="WARNING"
                )
        finally:
            self._claude_pool.stop()

    def _run_streaming_phases(self):
        """Run scrape/enrich/claude as overlapping streaming pipeline.

        This replaces phases 1-5 (scrape through claude_analysis) with a
        streaming pipeline that allows phases to overlap, reducing total
        wall-clock time by ~40%.

        Note: unit_import and download_images are skipped in streaming mode
        as they require all listings to be available first.
        """
        logger.info("Running streaming pipeline (scrape -> enrich -> claude)...")

        stats = run_streaming_pipeline(
            user_config=self.user_config,
            maps_api_key=self.maps_api_key,
            claude_invoker=self.claude,
            db=self.db,
            zip_codes=self.zip_codes,
            max_spend=self.max_spend,
            max_workers=3,
            tracker=self.tracker,
            user_id=self.user_id,
        )

        self.stats["listings_scraped"] = stats["scraped"]
        self.stats["claude_analyzed"] = stats["analyzed"]
        self.stats["scams_detected"] = stats["scams_detected"]
        self.errors.extend(stats.get("errors", []))

        logger.info(
            f"Streaming pipeline complete: {stats['scraped']} scraped, {stats['analyzed']} analyzed"
        )

    def _phase_scrape(self):
        """Phase 1: Scrape listings using scraper_phase module."""
        logger.info(f"Phase 1: Scraping for user {self.user_id}...")
        logger.info(f"  Target cities: {self.target_cities}")
        logger.info(f"  Max price: ${self.user_config.budget_max}")
        if self.max_spend is not None:
            logger.info(f"  Spend limit: ${self.max_spend:.2f}")

        # scrape_all_sources is synchronous (Playwright sync API can't run in asyncio)
        listings, errors = scrape_all_sources(
            target_cities=self.target_cities,
            max_price=self.user_config.budget_max,
            zip_codes=self.zip_codes,
            max_spend=self.max_spend,
            listing_mode=self.listing_mode,
            sold_lookback=self.sold_lookback if self.listing_mode == "sold" else None,
        )

        self.errors.extend(errors)

        # Store listings in database
        for listing in listings:
            self.db.insert_listing(listing)

        self.stats["listings_scraped"] = len(listings)
        logger.info(f"Scraped {len(listings)} listings total")

        # Quality gate: check if we have enough data for Claude analysis.
        # Skip the gate for sold mode — sold-only runs are reference data and
        # the "missing descriptions" criterion isn't load-bearing.
        if self.listing_mode == "sold":
            return

        quality = check_listing_quality(listings)
        self.stats["data_quality"] = quality

        if quality["is_critical_failure"]:
            issues = "; ".join(quality["issues"])
            logger.error(f"CRITICAL DATA QUALITY FAILURE: {issues}")
            raise DataQualityError(
                f"Pipeline halted due to critical data quality issues: {issues}. "
                f"This usually means fetch_details=True is not working or scrapers "
                f"are not returning descriptions. Check Apify actor configuration."
            )

    def _phase_fetch_details(self):
        """Phase 2: Detail fetching now handled by Apify in scraper_phase."""
        logger.info("Phase 2: Detail fetching (handled by Apify)...")
        # Apify scrapers return full details, no additional fetching needed
        self.stats["details_fetched"] = 0

    def _phase_unit_import(self):
        """Phase 2b: Import individual units from building floor plans in cache.

        Note: Units are stored in DB but excluded from sheet (no yards for large active dog).
        We skip enrichment since they won't be displayed.
        """
        logger.info(
            "Phase 2b: Importing units from building cache (DB only, no enrichment)..."
        )

        from src.pipeline.unit_import_phase import import_units_from_cache

        cache_dir = Path(".apify_cache")
        stats = import_units_from_cache(
            cache_dir=cache_dir,
            db_path="listings.db",
            target_cities=self.target_cities,
            max_price=self.user_config.budget_max,
            min_sqft=400,
        )

        self.stats["units_imported"] = stats["units_imported"]
        self.stats["units_updated"] = stats["units_updated"]
        logger.info(
            f"Imported {stats['units_imported']} units, "
            f"updated {stats['units_updated']} (stored in DB, excluded from sheet)"
        )

    def _phase_enrich(self):
        """Phase 3: Enrich listings with geocoding, noise, commutes."""
        logger.info("Phase 3: Enriching data...")

        geocoded_count, noise_count, commute_count, errors, stats = enrich_listings(
            db=self.db,
            target_cities=self.target_cities,
            maps_api_key=self.maps_api_key,
            tracker=self.tracker,
        )

        self.errors.extend(errors)
        logger.info(
            f"Enriched: {geocoded_count} geocoded, {noise_count} noise scores, "
            f"{commute_count} commutes calculated"
        )
        logger.info(
            f"Enrich stats: {stats['enriched']} enriched, {stats['skipped']} skipped"
        )

    def _phase_demographics(self):
        """Phase 3b: Enrich listings with Census demographics."""
        logger.info("Phase 3b: Enriching demographics...")

        # Enrich primary mode AND sold (useful for sold-comp demographic comparison).
        # Skip the other two modes — no point geocoding rent data when running buy.
        stats = enrich_demographics(
            db=self.db,
            tracker=self.tracker,
            listing_mode=None,  # all modes — but get_listings() default still includes sold
        )

        self.stats['demographics_enriched'] = stats['enriched']
        logger.info(f"Demographics: {stats['enriched']} enriched, {stats['skipped']} skipped")

    def _phase_download_images(self):
        """Phase 4: Download listing images locally (Insync syncs to Drive).

        Includes sold listings when include_sold_comps is set, so they
        get image-mode Claude analysis on equal footing with primary
        listings. (Sold-only mode still fetches only sold images.)
        """
        modes = [self.listing_mode]
        if self.user_config.include_sold_comps and self.listing_mode != "sold":
            modes.append("sold")
        all_listings = [
            l for m in modes for l in self.db.get_listings(listing_mode=m)
        ]

        listings_for_download = [
            {
                "address": listing.get("address", ""),
                "city": listing.get("city", ""),
                "image_urls": listing.get("image_urls", ""),
            }
            for listing in all_listings
        ]

        logger.info("Phase 4: Downloading images locally...")
        images_dir = Path(__file__).parent.parent / "images"
        stats = download_listing_images(
            listings_for_download,
            images_dir,
            max_images_per_listing=10,
            max_workers=10,
            image_cache=self.cache.images,
        )

        self.stats["images_downloaded"] = stats["images_downloaded"]
        logger.info(
            f"Downloaded {stats['downloaded']} folders, {stats['images_downloaded']} images"
        )

        # Enable cron job to update DB when Insync syncs to Drive
        import subprocess
        result = subprocess.run(
            ["python", "scripts/sync_images_to_db.py", "--install-cron"],
            capture_output=True,
            text=True,
        )
        if result.returncode == 0:
            logger.info("Cron job enabled for Drive sync")
        else:
            logger.warning(f"Failed to enable cron: {result.stderr}")

    def _phase_claude_analysis(self):
        """Phase 5: Analyze listings with Claude using claude_analysis_phase module (parallel)."""
        logger.info("Phase 5: Claude analysis (parallel)...")

        eligible = self._get_eligible_listings()

        stats = run_claude_analysis(
            listings=eligible,
            claude_invoker=self.claude,
            db=self.db,
            max_workers=3,
            tracker=self.tracker,
            user_id=self.user_id,
        )

        # Accumulate, don't overwrite — the streaming pipeline may have
        # already analyzed some listings before this batch phase ran
        # (claude_analyzed set at weekly_pipeline.py:443). Overwriting
        # would zero out the streaming count when the batch phase finds
        # no remaining work to do.
        self.stats["claude_analyzed"] += stats["analyzed"]
        self.stats["scams_detected"] += stats["scams_detected"]
        self.errors.extend(stats["errors"])

    def _phase_extract_utilities(self):
        """Phase 5b: Batch extract utilities for listings missing utility data.

        Processes the primary listing_mode, plus sold when include_sold_comps
        is set — the user wants sold listings on the same footing as primary.
        For sold listings the description rarely mentions tenant utilities
        (they're ownership transactions), so most will resolve to all-false
        cheaply in a single batch call.
        """
        logger.info("Phase 5b: Extracting utilities (batch)...")

        modes = [self.listing_mode]
        if self.user_config.include_sold_comps and self.listing_mode != "sold":
            modes.append("sold")

        total = 0
        for mode in modes:
            count = run_utilities_extraction(
                db_path="listings.db",
                force_reanalyze=False,
                batch_size=30,
                invoker=self.claude,
                listing_mode=mode,
                # Don't burn Claude quota on listings outside the user's
                # actual zip set.
                target_zip_codes=self.zip_codes,
            )
            total += count
            if len(modes) > 1:
                logger.info(f"  Utilities ({mode}): {count} listings")

        self.stats["utilities_extracted"] = total
        logger.info(f"Extracted utilities for {total} listings")

    def _phase_sold_comps(self):
        """Phase 1b: scrape recently-sold comps into the DB.

        Runs early — right after the primary scrape, before any Claude
        analysis. Sold listings then flow through every downstream phase
        (demographics, image download, Claude analysis, utilities,
        scoring) on the same footing as primary listings. The Sales-tab
        write itself is handled later by _phase_update_sheet, which now
        renders both Listings and Sales tabs in one pass.
        """
        if not self.user_config.include_sold_comps:
            logger.info("Phase 1b (sold_comps): skipped — include_sold_comps=False")
            return
        if self.listing_mode == "sold":
            logger.info(
                "Phase 1b (sold_comps): skipped — primary mode is already sold; "
                "main scrape already pulled them."
            )
            return

        logger.info(
            f"Phase 1b (sold_comps): scraping sold comps (lookback={self.sold_lookback})..."
        )

        sold_listings, sold_errors = scrape_all_sources(
            target_cities=self.target_cities,
            max_price=self.user_config.budget_max,
            zip_codes=self.zip_codes,
            max_spend=self.max_spend,
            listing_mode="sold",
            sold_lookback=self.sold_lookback,
        )

        self.errors.extend(sold_errors)

        # Persist sold listings to DB (same pattern as _phase_scrape).
        for listing in sold_listings:
            if listing.get("url"):
                self.db.insert_listing(listing)

        self.stats["sold_comps_scraped"] = len(sold_listings)
        logger.info(f"Sold comps: scraped {len(sold_listings)} listings")

    def _write_sales_tab(self) -> None:
        """Write Sales tab from sold listings in DB.

        Mirrors the Listings-tab schema (same scoring, same column order) plus
        sold-specific prefix columns (Sold Date, Sold Price, $/Sqft, ...).
        Called from _phase_update_sheet when include_sold_comps is set, and
        directly from _phase_update_sheet_sold when primary mode is sold.
        """
        from src.analysis_store import AnalysisStore
        from src.pipeline.output.sold_sheet_builder import (
            build_sold_sheet_rows,
            get_sold_sheet_columns,
        )
        from src.sheets import get_columns_for_user

        sheet_id = self.user_config.sheet_id or self.config.sheet_id
        sales_client = SheetsClient(
            sheet_id, self.config.google_credentials_path, "Sales"
        )
        analysis_store = AnalysisStore(self.db.session)

        user_columns = get_columns_for_user(
            self.user_config.sheet_hidden_columns,
            custom_columns=self.user_config.sheet_custom_columns,
            commute_destinations=self.user_config.commute_destinations,
            scoring_weights=self.user_config.scoring_weights,
        )
        columns = get_sold_sheet_columns(user_columns)

        sold_in_db = self.db.get_listings(listing_mode="sold")
        rows = build_sold_sheet_rows(
            sold_in_db,
            analysis_store=analysis_store,
            user_id=self.user_id,
            max_budget=self.user_config.budget_max,
            target_budget=self.user_config.budget_target,
            target_cities=self.target_cities,
            scoring_weights=self.user_config.scoring_weights,
            commute_weights=self.user_config.commute_weights,
            commute_destinations=self.user_config.commute_destinations,
            demographics_weights=self.user_config.demographics_weights,
            user_config=self.user_config,
        )
        stats = sales_client.update_from_rows(rows, columns)
        self.stats["sales_tab_rows"] = stats.get("updated", 0)
        logger.info(
            f"Sales tab: wrote {stats.get('updated', 0)} rows "
            f"({len(sold_in_db)} total sold in DB)"
        )

    def _phase_update_sheet_sold(self):
        """Phase 6 (primary mode = sold): Render sold comps to the Sales tab.

        Sold-only runs (listing_mode='sold') skip the Listings tab entirely
        and write the full scoring view to Sales. Other runs use
        _write_sales_tab as a side effect of _phase_update_sheet.
        """
        logger.info("Phase 6 (sold): Updating Sales tab...")
        self._write_sales_tab()
        self.stats["sheet_rows"] = self.stats.get("sales_tab_rows", 0)

    def _phase_update_sheet_preview(self):
        """Phase 5.5: Early sheet write — render the sheet BEFORE Claude.

        Identical to _phase_update_sheet except it's a no-op when the sheet
        hasn't received any new data this run. Lets the user browse the
        dataset (price, sqft, schools, demographics, quiet) while Claude is
        still grinding through image analysis. Listings without a Claude
        analysis show Look/Dog defaulted to 50 and AI="" so the user can
        tell preliminary scores from final ones. The later _phase_update_sheet
        call overwrites these rows with the full-Claude scores.
        """
        logger.info("Phase 5.5: Preview sheet write (decoupled from Claude)...")
        self._phase_update_sheet()

    def _phase_update_sheet(self):
        """Phase 6: Update Google Sheet with user-specific analysis."""
        if self.listing_mode == "sold":
            return self._phase_update_sheet_sold()

        logger.info("Phase 6: Updating Google Sheet...")

        from src.analysis_store import AnalysisStore
        from src.sheets import get_columns_for_user

        analysis_store = AnalysisStore(self.db.session)

        existing_rows = self.sheets.read_all()
        existing_headers = self.sheets.get_headers(use_cache=False)
        url_to_status = {r.get("URL", ""): r.get("Status", "") for r in existing_rows}

        columns = get_columns_for_user(
            self.user_config.sheet_hidden_columns,
            custom_columns=self.user_config.sheet_custom_columns,
            commute_destinations=self.user_config.commute_destinations,
            scoring_weights=self.user_config.scoring_weights,
        )
        system_columns = set(columns)

        # Identify columns not managed by the pipeline (user-added + Rating/State)
        from src.sheets import MANAGED_COLUMNS

        preserve_columns = [
            col for col in existing_headers
            if col and col not in MANAGED_COLUMNS
        ]

        # Preserve values for non-managed columns keyed by URL
        url_to_preserved: dict[str, dict[str, str]] = {}
        for r in existing_rows:
            url = r.get("URL", "")
            if not url:
                continue
            preserved = {
                col: r.get(col, "")
                for col in preserve_columns
                if r.get(col, "")
            }
            if preserved:
                url_to_preserved[url] = preserved

        # Extra columns the user added (not in our system column list)
        extra_columns = [col for col in preserve_columns if col not in system_columns]

        rows = build_sheet_rows(
            listings=self.db.get_listings(listing_mode=self.user_config.listing_mode),
            analysis_store=analysis_store,
            user_id=self.user_id,
            url_to_status=url_to_status,
            max_budget=self.user_config.budget_max,
            target_budget=self.user_config.budget_target,
            target_cities=self.target_cities,
            scoring_weights=self.user_config.scoring_weights,
            commute_weights=self.user_config.commute_weights,
            commute_destinations=self.user_config.commute_destinations,
            demographics_weights=self.user_config.demographics_weights,
            min_sqft=self.user_config.min_sqft,
            needs_dog_space=self.user_config.needs_dog_space,
            # Zillow returns 'San Diego' for neighborhood-zip listings; filter
            # by the user's actual zip set so Carmel Valley etc. don't get
            # dropped on a city-name mismatch.
            target_zip_codes=self.zip_codes,
            sfh_only=self.user_config.sfh_only,
            user_config=self.user_config,
        )

        # Merge preserved user data back into built rows
        for row in rows:
            url = row.get("URL", "")
            if url and url in url_to_preserved:
                row.update(url_to_preserved[url])

        # Append extra user-added columns so they survive header replacement
        if extra_columns:
            columns = columns + extra_columns

        stats = self.sheets.update_from_rows(rows, columns)
        commute_columns = [
            d["name"].title() for d in (self.user_config.commute_destinations or [])
        ]
        apply_sheet_formatting(self.sheets, commute_columns=commute_columns or None)

        self.stats["sheet_rows"] = stats.get("updated", 0)
        logger.info(f"Updated {stats.get('updated', 0)} rows in sheet")

        # When include_sold_comps is set, also render the Sales tab so the
        # newly-analyzed sold listings show up alongside the Listings tab.
        if (
            self.user_config.include_sold_comps
            and self.listing_mode != "sold"
        ):
            self._write_sales_tab()

    def _phase_verify_freshness(self):
        """Phase 6b: Verify Craigslist listings are still active."""
        logger.info("Phase 6b: Verifying listing freshness...")

        stats = verify_listing_freshness(
            self.sheets, max_checks=30, cache=self.cache.freshness
        )

        self.stats["expired_marked"] = stats["expired_count"]
        if stats["expired_count"] > 0:
            logger.info(
                f"Marked {stats['expired_count']} expired listings as UNAVAILABLE"
            )

    def _phase_send_email(self):
        """Phase 7: Send email using output_phase module."""
        logger.info("Phase 7: Sending email...")

        stats = send_email(
            email_sender=self.email,
            sheets_client=self.sheets,
            sheet_id=self.config.sheet_id,
            test_mode=self.test_mode,
            get_image_url=self._get_listing_image_url,
            run_id=self.run_id,
            user_id=self.user_id,
            tracker=self.sent_tracker,
        )

        self.stats["email_sent"] = stats.get("email_sent", False)

    def _get_eligible_listings(self) -> list[dict]:
        """Get listings filtered to match update_sheet criteria.

        Must keep the filter args in lockstep with the build_sheet_rows call
        in _phase_update_sheet — otherwise Claude analysis (which uses this
        method) and the rendered sheet diverge.

        When include_sold_comps is set, sold listings are included in
        eligibility so they get the same Claude analysis + scoring as the
        primary mode listings. They still render to the Sales tab (not
        Listings) — that split is enforced in _phase_update_sheet, not here.
        """
        primary = self.db.get_listings(listing_mode=self.user_config.listing_mode)
        if self.user_config.include_sold_comps and self.listing_mode != "sold":
            sold = self.db.get_listings(listing_mode="sold")
            listings = primary + sold
        else:
            listings = primary
        return filter_eligible_listings(
            listings=listings,
            target_cities=self.target_cities,
            max_budget=self.user_config.budget_max,
            min_sqft=self.user_config.min_sqft,
            needs_dog_space=self.user_config.needs_dog_space,
            target_zip_codes=self.zip_codes,
            sfh_only=self.user_config.sfh_only,
        )

    def _get_listing_image_url(self, listing: dict) -> str | None:
        """Get an image URL for a listing from the database."""
        url = listing.get("URL", "")
        if not url:
            return None

        for db_listing in self.db.get_listings():
            if db_listing.get("url") == url:
                image_urls = db_listing.get("image_urls")
                if image_urls:
                    if isinstance(image_urls, str):
                        return image_urls
                    elif isinstance(image_urls, list) and image_urls:
                        return image_urls[0]
                break
        return None


def main():
    """Entry point for the pipeline."""
    import argparse

    parser = argparse.ArgumentParser(
        description="Weekly rental recommendations pipeline"
    )
    parser.add_argument(
        "--user",
        type=str,
        help=f"User to run pipeline for. Available: {', '.join(list_users())}",
    )
    parser.add_argument(
        "--init-sheets",
        action="store_true",
        help="Initialize all user spreadsheets with required tabs (Listings, Config, Golden)"
    )
    parser.add_argument(
        "--test", action="store_true", help="Run in test mode (email to Alex)"
    )
    parser.add_argument(
        "--from-phase", type=str, choices=PHASES, help="Start from specific phase"
    )
    parser.add_argument(
        "--skip-email", action="store_true", help="Skip email sending phase"
    )
    parser.add_argument(
        "--status", action="store_true", help="Show checkpoint status and exit"
    )
    parser.add_argument(
        "--clear", action="store_true", help="Clear checkpoint and exit"
    )
    parser.add_argument(
        "--max-spend",
        type=float,
        default=None,
        help="Maximum API spend in dollars (e.g., 1.0 for $1 limit)",
    )
    parser.add_argument(
        "--quota-floor-pct",
        type=float,
        default=80.0,
        help=(
            "Pre-flight Claude-quota guard: refuse to run if the current "
            "5h, 7d, or 7d-Opus utilization (from Anthropic's /api/oauth/"
            "usage endpoint, same source as the in-CLI /usage command) is "
            "at or above this percentage. Default 80 — i.e. keep at least "
            "20%% headroom in each window."
        ),
    )
    parser.add_argument(
        "--ignore-quota-guard",
        action="store_true",
        help="Bypass the Claude-quota pre-flight check. USE WITH CARE.",
    )
    parser.add_argument(
        "--phases",
        type=str,
        nargs="+",
        default=None,
        help=f"Run ONLY these phases (default: all). "
             f"Presets: {', '.join(PHASE_PRESETS.keys())}. "
             f"Phases: {', '.join(PHASES)}",
    )
    parser.add_argument(
        "--skip-phases",
        type=str,
        nargs="+",
        choices=PHASES,
        default=[],
        help="Phases to skip (e.g., --skip-phases claude_analysis extract_utilities)",
    )
    parser.add_argument(
        "--no-streaming",
        action="store_true",
        help="Disable streaming pipeline (use sequential phases instead)",
    )
    parser.add_argument(
        "--zip-codes",
        type=str,
        nargs="+",
        default=None,
        help="Override default zip codes (e.g., --zip-codes 92101 92103)",
    )
    parser.add_argument(
        "--sync-yaml",
        action="store_true",
        help="Sync config from sheet to YAML file and exit (sheet is source of truth)",
    )
    parser.add_argument(
        "--refresh-config-sheet",
        action="store_true",
        help="Refresh config sheet with current schema (adds new fields from CONFIG_SCHEMA)",
    )
    parser.add_argument(
        "--copy-to-golden",
        action="store_true",
        help="Copy current Listings tab to Golden tab (establishes baseline for regression testing)"
    )
    parser.add_argument(
        "--scrape-sold-only",
        action="store_true",
        help="Run a sold-comparables-only scrape using the user's sold_lookback window. "
             "Forces listing_mode='sold' and uses the 'sold-only' phase preset (scrape + details + sheet).",
    )
    # Note: --drive-upload would require shared drive or OAuth delegation
    # Service accounts can't upload to personal Drive, so Insync mode is the default
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    )

    # Handle --init-sheets before user validation (doesn't need --user)
    if args.init_sheets:
        from config import get_config
        config = get_config()
        from src.sheet_initializer import initialize_all_user_sheets
        results = initialize_all_user_sheets(config.google_credentials_path)
        for user_id, created in results.items():
            if created:
                print(f"{user_id}: Created tabs: {', '.join(created)}")
            else:
                print(f"{user_id}: All tabs already exist")
        return

    # Handle --copy-to-golden (requires --user)
    if args.copy_to_golden:
        if not args.user:
            print("Error: --copy-to-golden requires --user")
            sys.exit(1)
        from config import get_config
        config = get_config()
        user_config = load_user_config(args.user)
        sheet_id = user_config.sheet_id or config.sheet_id

        # Read Listings
        listings_client = SheetsClient(sheet_id, config.google_credentials_path, "Listings")
        rows = listings_client.read_all()
        headers = listings_client.get_headers()

        if not rows:
            print(f"No data in Listings tab for {args.user}")
            sys.exit(1)

        # Write to Golden
        golden_client = SheetsClient(sheet_id, config.google_credentials_path, "Golden")
        golden_client.update_from_rows(rows, headers)

        print(f"Copied {len(rows)} rows from Listings to Golden for {args.user}")
        return

    # Validate user exists (required for all other operations)
    if not args.user:
        print("Error: --user is required (unless using --init-sheets)")
        print(f"Available users: {', '.join(list_users())}")
        sys.exit(1)

    try:
        load_user_config(args.user)
    except FileNotFoundError as e:
        print(f"Error: {e}")
        print(f"Available users: {', '.join(list_users())}")
        sys.exit(1)

    if args.status:
        print(get_status())
        return

    if args.clear:
        clear_checkpoint()
        print("Checkpoint cleared")
        return

    if args.sync_yaml:
        # Legacy option: now saves config to DB instead of YAML
        user_config = load_user_config(args.user)
        db = Database()
        db.save_user_config(args.user, user_config)
        print(f"Saved config to DB for {args.user}")
        return

    if args.refresh_config_sheet:
        from config import get_config
        config = get_config()
        user_config = load_user_config(args.user)
        sheet_id = user_config.sheet_id or config.sheet_id
        write_config_to_sheet(
            spreadsheet_id=sheet_id,
            credentials_path=config.google_credentials_path,
            user_config=user_config,
            sheet_name=get_config_tab_name(args.user),
        )
        print(f"Refreshed {get_config_tab_name(args.user)} sheet with current schema")
        return

    # Resolve which phases to skip
    if args.scrape_sold_only:
        # Force the sold-only preset; user's explicit --phases override still wins.
        run_phases = PHASE_PRESETS["sold-only"]
        if args.phases:
            run_phases = []
            for p in args.phases:
                if p in PHASE_PRESETS:
                    run_phases.extend(PHASE_PRESETS[p])
                elif p in PHASES:
                    run_phases.append(p)
                else:
                    parser.error(f"Unknown phase or preset: {p}")
        skip = set(PHASES) - set(run_phases)
    elif args.phases:
        run_phases = []
        for p in args.phases:
            if p in PHASE_PRESETS:
                run_phases.extend(PHASE_PRESETS[p])
            elif p in PHASES:
                run_phases.append(p)
            else:
                parser.error(f"Unknown phase or preset: {p}")
        skip = set(PHASES) - set(run_phases)
    else:
        skip = set(args.skip_phases)

    pipeline = WeeklyPipeline(
        user_id=args.user,
        test_mode=args.test,
        max_spend=args.max_spend,
        streaming=not args.no_streaming,
        zip_codes=args.zip_codes,
        sold_only=args.scrape_sold_only,
    )

    # Pre-flight Claude-quota guard. Reads live utilization % from the same
    # /api/oauth/usage endpoint the in-CLI /usage command uses, and refuses
    # the run if any window (5h, 7d, 7d-Opus) is at/above the floor.
    # Anthropic exposes utilization only as a percent (not raw tokens), so
    # we can't project a run's cost as a delta — we only block on the
    # *current* state. Caller has to size the run conservatively given
    # the headroom shown.
    from scripts.check_claude_quota import check_or_die

    check_or_die(
        floor_pct=args.quota_floor_pct,
        ignore=args.ignore_quota_guard,
    )

    pipeline.run(from_phase=args.from_phase, skip_email=args.skip_email, skip_phases=skip)


if __name__ == "__main__":
    main()
