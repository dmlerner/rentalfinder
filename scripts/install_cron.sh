#!/bin/bash
# scripts/install_cron.sh
# Installs cron job to run pipeline every Friday at 5pm

SCRIPT_DIR="/home/you/Drive/coding/rentalfinder"
LOG_FILE="/var/log/rental_pipeline.log"

# Create log file if needed
sudo touch "$LOG_FILE"
sudo chown alex:alex "$LOG_FILE"

# Add cron job (Friday 5pm)
(crontab -l 2>/dev/null | grep -v "run_pipeline.sh"; echo "0 17 * * 5 cd \"$SCRIPT_DIR\" && ./scripts/run_pipeline.sh >> $LOG_FILE 2>&1") | crontab -

echo "Cron job installed. Pipeline will run every Friday at 5pm."
echo "Logs: $LOG_FILE"
echo ""
echo "To test now: ./scripts/run_pipeline.sh"
echo "To view cron: crontab -l"
echo "To remove: crontab -l | grep -v run_pipeline.sh | crontab -"
