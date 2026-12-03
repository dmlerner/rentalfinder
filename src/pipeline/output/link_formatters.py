"""Link formatting functions for Google Sheets - maps, directions, images."""

from urllib.parse import quote

def format_maps_link(address: str, city: str, zip_code: str | None = None) -> str:
    """Format address as a Google Maps hyperlink formula.

    Returns a HYPERLINK formula for Google Sheets that displays the address
    but links to Google Maps search for that location.
    Handles undisclosed addresses by falling back to city/zip.
    """
    # Handle undisclosed or missing addresses
    is_undisclosed = not address or "undisclosed" in address.lower()

    if is_undisclosed:
        if city and zip_code:
            location = f"{city}, CA {zip_code}"
            display = f"({city})"
        elif city:
            location = f"{city}, CA"
            display = f"({city})"
        elif zip_code:
            location = zip_code
            display = f"({zip_code})"
        else:
            return ""
    else:
        location = f"{address}, {city}, CA" if city else f"{address}, CA"
        display = address.replace('"', '""')

    encoded = quote(location)
    maps_url = f"https://www.google.com/maps/search/?api=1&query={encoded}"
    return f'=HYPERLINK("{maps_url}", "{display}")'


def format_directions_link(
    minutes: int | None,
    address: str,
    city: str,
    zip_code: str | None,
    destination_key: str,
    destination_address: str | None = None,
) -> str:
    """Format commute time as a Google Maps directions hyperlink.

    Args:
        minutes: Drive time in minutes (displayed value)
        address: Origin address
        city: Origin city
        zip_code: Origin zip code
        destination_key: One of 'work', 'oakdale', 'pine_hills', etc.
        destination_address: Explicit destination address (overrides legacy lookup)

    Returns:
        HYPERLINK formula for directions, or empty string if no data
    """
    if minutes is None:
        return ""

    destination = destination_address or ""
    if not destination:
        return str(minutes) if minutes else ""

    # Build origin location (handle undisclosed)
    is_undisclosed = not address or "undisclosed" in address.lower()
    if is_undisclosed:
        if city and zip_code:
            origin = f"{city}, CA {zip_code}"
        elif city:
            origin = f"{city}, CA"
        elif zip_code:
            origin = zip_code
        else:
            return str(minutes) if minutes else ""
    else:
        origin = f"{address}, {city}, CA" if city else f"{address}, CA"

    encoded_origin = quote(origin)
    encoded_dest = quote(destination)
    directions_url = f"https://www.google.com/maps/dir/?api=1&origin={encoded_origin}&destination={encoded_dest}"

    return f'=HYPERLINK("{directions_url}", {minutes})'


def format_images_link(drive_folder_url: str | None) -> str:
    """Format Images column as HYPERLINK to Drive folder, or empty if no URL."""
    if not drive_folder_url:
        return ""
    return f'=HYPERLINK("{drive_folder_url}", "folder")'
