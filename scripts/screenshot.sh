#!/bin/bash
# Screenshot a window by title without changing workspaces
# Usage: ./screenshot.sh [window_title] [output_file]

WINDOW_TITLE="${1:-frontend1234}"
OUTPUT_FILE="${2:-/tmp/screenshot.png}"

# Find window ID by title (search all desktops)
WINDOW_ID=$(xdotool search --name "$WINDOW_TITLE" | head -1)

if [ -z "$WINDOW_ID" ]; then
    echo "Error: Window with title '$WINDOW_TITLE' not found"
    exit 1
fi

# Take screenshot with maim
maim -i "$WINDOW_ID" "$OUTPUT_FILE"

if [ $? -eq 0 ]; then
    echo "Screenshot saved to: $OUTPUT_FILE"
else
    echo "Error: Failed to take screenshot"
    exit 1
fi
