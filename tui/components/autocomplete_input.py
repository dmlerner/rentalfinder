"""Autocomplete input widget with fuzzy city matching."""

from rich.text import Text
from textual.widgets import Input


class AutocompleteInput(Input):
    """Input widget with city autocomplete support."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.cities = []
        self.suggestion = ""
        self.suggestion_full_match = ""  # Store the full city name for display

    def _fuzzy_match(self, query: str, text: str) -> int:
        """Simple fuzzy matching score. Returns -1 if no match, else a score (lower is better)."""
        query = query.lower()
        text = text.lower()

        # Exact match
        if query == text:
            return 0

        # Starts with query
        if text.startswith(query):
            return 1

        # Contains query
        if query in text:
            return 2

        # Fuzzy match: all chars in order
        qi = 0
        for char in text:
            if qi < len(query) and char == query[qi]:
                qi += 1
        if qi == len(query):
            return 3

        return -1

    def _get_best_city_match(self, partial: str) -> str:
        """Get best matching city for the partial input."""
        if not partial or not self.cities:
            return ""

        # Score all cities
        matches = []
        for city in self.cities:
            score = self._fuzzy_match(partial, city)
            if score >= 0:
                matches.append((score, city))

        if not matches:
            return ""

        # Return best match (lowest score)
        matches.sort()
        return matches[0][1]

    def render(self) -> Text:
        """Render the input with inline suggestion."""
        # Get the base rendering from parent
        result = Text(self.value)

        # If we have a suggestion, append it in gray
        if self.suggestion:
            result.append(self.suggestion, style="dim")

        return result

    def on_input_changed(self, event: Input.Changed) -> None:
        """Update suggestion when input changes."""
        value = self.value

        # Check if we're in a city: input
        if "city:" in value.lower():
            # Extract the part after city:
            parts = value.lower().split("city:", 1)
            if len(parts) == 2:
                city_part = parts[1].split()[0] if parts[1].split() else parts[1]

                if city_part:
                    best_match = self._get_best_city_match(city_part)
                    if best_match and best_match.lower().startswith(city_part.lower()):
                        # Store suggestion for rendering (only the completion part)
                        self.suggestion = best_match[len(city_part) :]
                        self.suggestion_full_match = best_match
                        self.refresh()
                        return

        self.suggestion = ""
        self.suggestion_full_match = ""
        self.refresh()

    def _complete_city(self, input_str: str) -> str:
        """Auto-complete partial city name in the input string."""
        if "city:" not in input_str.lower():
            return input_str

        # Find the city: part (case-insensitive)
        lower_input = input_str.lower()
        city_idx = lower_input.find("city:")

        # Extract parts before and after city:
        before_city = input_str[: city_idx + 5]  # Keep "city:" part
        after_city_str = input_str[city_idx + 5 :]

        # Split after_city_str to get city part and anything after it
        parts = after_city_str.split()
        if not parts:
            return input_str

        city_partial = parts[0]
        rest = parts[1:] if len(parts) > 1 else []

        # Get best match
        best_match = self._get_best_city_match(city_partial)
        if best_match:
            # Build completed string
            completed = before_city + best_match
            if rest:
                completed += " " + " ".join(rest)
            return completed

        return input_str

    def _on_key(self, event) -> None:
        """Handle tab key for accepting suggestion."""
        if event.key == "tab" and self.suggestion:
            # Auto-complete city name
            self.value = self._complete_city(self.value)
            self.suggestion = ""
            self.suggestion_full_match = ""
            self.refresh()
            event.prevent_default()
            event.stop()
        else:
            super()._on_key(event)
