#!/usr/bin/env bash
set -euo pipefail

APP_ID="io.github.aman2060.DailyScore"
DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
BIN_HOME="${XDG_BIN_HOME:-$HOME/.local/bin}"
APPLICATIONS_DIR="$DATA_HOME/applications"

rm -f "$BIN_HOME/daily-score-tracker"
rm -f "$APPLICATIONS_DIR/$APP_ID.desktop"

if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database "$APPLICATIONS_DIR" >/dev/null 2>&1 || true
fi
printf 'Removed the launcher and icon. Your score database was not deleted.\n'
printf 'Remove it manually if desired: %s/daily-score-tracker\n' "$DATA_HOME"
