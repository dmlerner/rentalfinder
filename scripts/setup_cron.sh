#!/bin/bash
# scripts/setup_cron.sh
# Set up cron job for weekly pipeline

PROJECT_DIR="/home/you/Drive/coding/rentalfinder"
SCRIPT_PATH="$PROJECT_DIR/scripts/run_weekly.sh"

# Make sure script is executable
chmod +x "$SCRIPT_PATH"

# Add cron job: Friday at midnight (00:00)
# This gives all night to run before 5pm Friday email
CRON_LINE="0 0 * * 5 $SCRIPT_PATH"

# Check if already exists
if crontab -l 2>/dev/null | grep -q "run_weekly.sh"; then
    echo "Cron job already exists. Current crontab:"
    crontab -l | grep "run_weekly"
else
    # Add to crontab
    (crontab -l 2>/dev/null; echo "$CRON_LINE") | crontab -
    echo "Added cron job: $CRON_LINE"
fi

echo ""
echo "To test manually:"
echo "  TEST_MODE=1 $SCRIPT_PATH"
echo ""
echo "To view logs:"
echo "  tail -f '$PROJECT_DIR/logs/weekly_*.log'"
