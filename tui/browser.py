"""Main TUI browser for reviewing apartment listings using Textual."""

import socket
import threading
import webbrowser
from pathlib import Path

from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.widgets import DataTable, Footer, Header, Input, Static

from src.database import ListingDatabase
from tui.components.autocomplete_input import AutocompleteInput
from tui.utils.columns import COLUMN_TO_KEY_MAP, KEY_TO_COLUMN_MAP, get_column_headers
from tui.utils.filter_parser import merge_filters, parse_filter_command
from tui.utils.table_builder import TableDataBuilder


class ListingBrowser(App):
    """Interactive TUI for browsing and rating apartment listings."""

    CSS = """
    DataTable {
        height: 1fr;
    }

    .stats-panel {
        height: 3;
        background: $panel;
        padding: 0 1;
    }

    #filter_input {
        dock: bottom;
        height: 3;
        display: none;
    }

    #filter_input.visible {
        display: block;
    }
    """

    BINDINGS = [
        Binding("1", "rate_1_star", "", show=True),
        Binding("2", "rate_2_star", "", show=True),
        Binding("3", "rate_3_star", "", show=True),
        Binding("4", "rate_4_star", "", show=True),
        Binding("5", "rate_5_star", "", show=True),
        Binding("0", "rate_unrate", "Clear", show=True),
        Binding("o", "open_listing", "Open", show=True),
        Binding("i", "open_images", "Images", show=True),
        Binding("enter", "open_listing", "Open", show=False),
        Binding("w", "show_areas", "Where", show=True),
        Binding("/", "show_filter", "Filter", show=True),
        Binding("escape", "cancel_filter", "Cancel", show=False),
        Binding("q", "quit", "Quit", show=True),
        # Basic vim navigation
        Binding("j,down", "cursor_down", "Down", show=False),
        Binding("k,up", "cursor_up", "Up", show=False),
        # Vim page navigation
        Binding("ctrl+d", "page_down_half", "1/2 Page Down", show=False),
        Binding("ctrl+u", "page_up_half", "1/2 Page Up", show=False),
        Binding("ctrl+f", "page_down", "Page Down", show=False),
        Binding("ctrl+b", "page_up", "Page Up", show=False),
        # Vim jump to start/end
        Binding("g", "goto_top", "Go to Top", show=False),
        Binding("G", "goto_bottom", "Go to Bottom", show=False),
    ]

    def __init__(self, db: ListingDatabase, filters: dict | None = None):
        """Initialize the listing browser."""
        super().__init__()
        self.db = db
        self.filters = filters or {}
        self.listings = []
        self.title = "Rental Finder - Review Listings"
        self.g_pressed = False  # Track 'g' key for 'gg' command
        self.sort_column = "price"  # Default sort by price
        self.sort_direction = "asc"  # 'asc' or 'desc'
        self.image_server_port = None
        self.image_server_thread = None
        self._image_server_error = None
        self.image_counts = self._load_image_counts()

    def _load_image_counts(self) -> dict[str, int]:
        """Load count of actually downloaded images for each listing."""
        images_dir = Path(".images")
        if not images_dir.exists():
            return {}
        try:
            counts = {}
            for listing_dir in images_dir.iterdir():
                if listing_dir.is_dir():
                    listing_id = listing_dir.name
                    image_files = list(listing_dir.glob("*"))
                    counts[listing_id] = len(image_files)
            return counts
        except Exception:
            return {}

    def _find_available_port(self, start_port: int = 8080) -> int:
        """Find an available port starting from start_port."""
        port = start_port
        while port < start_port + 100:
            try:
                sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                sock.bind(("127.0.0.1", port))
                sock.close()
                return port
            except OSError:
                port += 1
        return start_port

    def _start_image_server(self):
        """Start the Flask image viewer server in a background thread."""
        try:
            import logging

            from src.viewer.image_viewer import app as flask_app

            self.image_server_port = self._find_available_port(8080)
            log = logging.getLogger("werkzeug")
            log.setLevel(logging.ERROR)

            def run_server():
                flask_app.run(
                    host="127.0.0.1",
                    port=self.image_server_port,
                    debug=False,
                    use_reloader=False,
                )

            self.image_server_thread = threading.Thread(target=run_server, daemon=True)
            self.image_server_thread.start()

            import time
            time.sleep(0.5)

        except Exception as e:
            self.image_server_port = None
            self._image_server_error = str(e)

    def compose(self) -> ComposeResult:
        """Create child widgets for the app."""
        yield Header()
        yield Static(id="stats", classes="stats-panel")
        yield DataTable(id="listings_table")
        yield AutocompleteInput(
            placeholder="Filter: price:2000-3000 beds:1-2 city:chula | -key to remove | empty to clear all | ESC to cancel",
            id="filter_input",
        )
        yield Footer()

    def on_mount(self) -> None:
        """Set up the data table when the app starts."""
        self._start_image_server()

        # Populate cities for autocomplete
        filter_input = self.query_one("#filter_input", AutocompleteInput)
        cursor = self.db.conn.cursor()
        cursor.execute(
            "SELECT DISTINCT city FROM listings WHERE city IS NOT NULL ORDER BY city"
        )
        filter_input.cities = [row[0] for row in cursor.fetchall()]

        self.load_listings()
        self.setup_table()
        self._sort_listings()
        self.populate_table()
        self.update_stats()

    def load_listings(self):
        """Load listings from database with current filters."""
        self.listings = self.db.get_listings_with_ratings(**self.filters)

    def setup_table(self):
        """Set up the data table columns."""
        table = self.query_one("#listings_table", DataTable)
        table.cursor_type = "row"
        table.zebra_stripes = True
        headers = get_column_headers(self.sort_column, self.sort_direction)
        table.add_columns(*headers)

    def populate_table(self):
        """Populate the table with listing data."""
        table = self.query_one("#listings_table", DataTable)
        table.clear(columns=True)

        headers = get_column_headers(self.sort_column, self.sort_direction)
        table.add_columns(*headers)

        # Use TableDataBuilder to create rows
        builder = TableDataBuilder(self.listings, self.image_counts)
        for listing in self.listings:
            row_values, row_key = builder.build_row(listing)
            table.add_row(*row_values, key=row_key)

    def update_stats(self):
        """Update the statistics panel."""
        stats_widget = self.query_one("#stats", Static)

        if not self.listings:
            stats_widget.update("No listings found.")
            return

        total = len(self.listings)
        star_counts = {str(i): sum(1 for l in self.listings if l.get("rating") == str(i)) for i in range(1, 6)}
        unrated = total - sum(star_counts.values())

        prices = [l["price"] for l in self.listings if l.get("price")]
        avg_price = sum(prices) / len(prices) if prices else 0

        stats_text = (
            f"[bold]Total:[/bold] {total} listings  |  "
            f"[bold]:[/bold] [green]{star_counts['5']}x5 {star_counts['4']}x4[/green] "
            f"[yellow]{star_counts['3']}x3[/yellow] [red]{star_counts['2']}x2 {star_counts['1']}x1[/red] "
            f"{unrated}x0  |  "
            f"[bold]Avg Price:[/bold] ${avg_price:,.0f}"
        )

        if self.filters:
            filter_parts = []
            if self.filters.get("max_price"):
                filter_parts.append(f"<=${self.filters['max_price']}")
            if self.filters.get("min_bedrooms"):
                filter_parts.append(f">={self.filters['min_bedrooms']}br")
            if filter_parts:
                stats_text += f"  |  [bold]Filters:[/bold] {', '.join(filter_parts)}"

        stats_widget.update(stats_text)

    def get_current_listing(self) -> dict | None:
        """Get the currently selected listing."""
        table = self.query_one("#listings_table", DataTable)
        if table.cursor_row is None or table.cursor_row >= len(self.listings):
            return None
        return self.listings[table.cursor_row]

    # Rating actions - consolidated using a helper
    def _rate_listing(self, rating: str):
        """Rate the current listing and advance cursor."""
        listing = self.get_current_listing()
        if listing:
            self.db.save_rating(listing["id"], rating)
            self.load_listings()
            self.populate_table()
            self.update_stats()
            self.action_cursor_down()

    def action_rate_1_star(self) -> None:
        self._rate_listing("1")

    def action_rate_2_star(self) -> None:
        self._rate_listing("2")

    def action_rate_3_star(self) -> None:
        self._rate_listing("3")

    def action_rate_4_star(self) -> None:
        self._rate_listing("4")

    def action_rate_5_star(self) -> None:
        self._rate_listing("5")

    def action_rate_unrate(self) -> None:
        """Clear rating for the current listing."""
        listing = self.get_current_listing()
        if listing:
            cursor = self.db.conn.cursor()
            cursor.execute(
                "DELETE FROM user_ratings WHERE listing_id = ?", (listing["id"],)
            )
            self.db.conn.commit()
            self.load_listings()
            self.populate_table()
            self.update_stats()
            self.action_cursor_down()

    def action_open_listing(self) -> None:
        """Open the current listing in browser."""
        listing = self.get_current_listing()
        if listing and listing.get("url"):
            webbrowser.open(listing["url"])

    def action_open_images(self) -> None:
        """Open the image viewer for the current listing."""
        listing = self.get_current_listing()
        if listing and listing.get("listing_id"):
            listing_id = listing["listing_id"]
            img_count = self.image_counts.get(listing_id, 0)

            if img_count == 0:
                self.notify("No images downloaded for this listing", severity="warning", timeout=5)
                return

            if self.image_server_port:
                url_local = f"http://localhost:{self.image_server_port}/listing/{listing_id}"
                try:
                    webbrowser.open(url_local)
                except Exception:
                    hostname = socket.gethostname()
                    url_remote = f"http://{hostname}:{self.image_server_port}/listing/{listing_id}"
                    msg = f"Browser failed to open.\nLocal: {url_local}\nRemote: {url_remote}\n({img_count} images)"
                    self.notify(msg, severity="warning", timeout=15)
            else:
                error_msg = "Image server failed to start"
                if self._image_server_error:
                    error_msg += f": {self._image_server_error}"
                self.notify(error_msg, severity="error", timeout=10)

    def action_show_areas(self) -> None:
        """Show area statistics."""
        area_stats = self.db.get_area_stats()

        lines = ["[bold cyan]Area Statistics[/bold cyan]\n"]
        for stat in area_stats:
            city = stat["city"] or "Unknown"
            total = stat["total_listings"]
            avg_price = f"${stat['avg_price']:,.0f}" if stat["avg_price"] else "N/A"

            area_listings = [l for l in self.listings if l.get("city") == city]
            star_5 = sum(1 for l in area_listings if l.get("rating") == "5")
            star_4 = sum(1 for l in area_listings if l.get("rating") == "4")
            star_3 = sum(1 for l in area_listings if l.get("rating") == "3")

            line = (
                f"[bold]{city}[/bold]: {total} listings, "
                f"Avg: {avg_price}  |  "
                f"[green]{star_5}x5 {star_4}x4[/green] [yellow]{star_3}x3[/yellow]"
            )
            lines.append(line)

        self.notify("\n".join(lines), severity="information", timeout=10)

    # Navigation actions
    def action_cursor_down(self) -> None:
        table = self.query_one("#listings_table", DataTable)
        table.action_cursor_down()

    def action_cursor_up(self) -> None:
        table = self.query_one("#listings_table", DataTable)
        table.action_cursor_up()

    def action_page_down_half(self) -> None:
        table = self.query_one("#listings_table", DataTable)
        visible_rows = table.size.height // 2
        for _ in range(visible_rows):
            table.action_cursor_down()

    def action_page_up_half(self) -> None:
        table = self.query_one("#listings_table", DataTable)
        visible_rows = table.size.height // 2
        for _ in range(visible_rows):
            table.action_cursor_up()

    def action_page_down(self) -> None:
        table = self.query_one("#listings_table", DataTable)
        table.action_page_down()

    def action_page_up(self) -> None:
        table = self.query_one("#listings_table", DataTable)
        table.action_page_up()

    def action_goto_top(self) -> None:
        if self.g_pressed:
            table = self.query_one("#listings_table", DataTable)
            table.move_cursor(row=0)
            self.g_pressed = False
        else:
            self.g_pressed = True
            self.set_timer(1.0, lambda: setattr(self, "g_pressed", False))

    def action_goto_bottom(self) -> None:
        table = self.query_one("#listings_table", DataTable)
        if self.listings:
            table.move_cursor(row=len(self.listings) - 1)

    def action_show_filter(self) -> None:
        filter_input = self.query_one("#filter_input", Input)
        filter_input.add_class("visible")
        filter_input.focus()

    def action_cancel_filter(self) -> None:
        filter_input = self.query_one("#filter_input", Input)
        if "visible" in filter_input.classes:
            filter_input.remove_class("visible")
            filter_input.value = ""
            table = self.query_one("#listings_table", DataTable)
            table.focus()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        """Handle filter input submission."""
        if event.input.id == "filter_input":
            filter_text = event.value.strip()

            event.input.remove_class("visible")
            event.input.value = ""
            if isinstance(event.input, AutocompleteInput):
                event.input.suggestion = ""
                event.input.suggestion_full_match = ""
                event.input.refresh()

            if filter_text:
                try:
                    parsed_filters = parse_filter_command(filter_text)
                    self.filters = merge_filters(self.filters, parsed_filters)
                    self.load_listings()
                    self.populate_table()
                    self.update_stats()
                except ValueError as e:
                    self.notify(f"Filter error: {e}", severity="error", timeout=3)
            else:
                # Empty input clears all filters
                self.filters = {}
                self.load_listings()
                self.populate_table()
                self.update_stats()

    def on_key(self, event) -> None:
        """Handle key presses for column sorting."""
        if event.key in KEY_TO_COLUMN_MAP:
            new_column = KEY_TO_COLUMN_MAP[event.key]

            if self.sort_column == new_column:
                self.sort_direction = "desc" if self.sort_direction == "asc" else "asc"
            else:
                self.sort_column = new_column
                self.sort_direction = "asc"

            self._sort_listings()
            self.populate_table()

            event.prevent_default()
            event.stop()

    def _sort_listings(self):
        """Sort the listings based on current sort column and direction."""
        if not self.sort_column or not self.listings:
            return

        sort_key = COLUMN_TO_KEY_MAP.get(self.sort_column)
        if not sort_key:
            return

        def get_sort_value(listing):
            # Special case for price per sqft (calculated)
            if sort_key == "price_per_sqft":
                price = listing.get("price")
                sqft = listing.get("sqft")
                if price is not None and sqft is not None and sqft > 0:
                    return price / sqft
                return float("inf") if self.sort_direction == "asc" else float("-inf")

            value = listing.get(sort_key)
            if value is None:
                return float("inf") if self.sort_direction == "asc" else float("-inf")
            if sort_key == "rating":
                if value in ["1", "2", "3", "4", "5"]:
                    return int(value)
                return 0
            if isinstance(value, str):
                return value.lower()
            return value

        reverse = self.sort_direction == "desc"
        self.listings.sort(key=get_sort_value, reverse=reverse)


def run_browser(db: ListingDatabase, filters: dict | None = None):
    """Run the listing browser app."""
    app = ListingBrowser(db, filters)
    app.run()
