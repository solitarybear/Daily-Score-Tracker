#!/usr/bin/env bash
set -euo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_ID="io.github.aman2060.DailyScore"
DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
BIN_HOME="${XDG_BIN_HOME:-$HOME/.local/bin}"
APPLICATIONS_DIR="$DATA_HOME/applications"
ICON_FILE="$APP_DIR/assets/$APP_ID.svg"
DESKTOP_FILE="$APPLICATIONS_DIR/$APP_ID.desktop"

if [ ! -x "$APP_DIR/.venv/bin/python" ]; then
  printf 'Creating project venv with access to system GTK packages...\n'
  python3 -m venv --system-site-packages "$APP_DIR/.venv"
fi

"$APP_DIR/.venv/bin/python" -c 'import gi, cairo, sqlite3; gi.require_version("Gtk", "4.0"); gi.require_version("Adw", "1"); from gi.repository import Gtk, Adw' || {
  printf 'Missing GTK4, libadwaita, PyGObject, or Cairo. Install: python3-gi python3-gi-cairo gir1.2-gtk-4.0 gir1.2-adw-1 sqlite3 libgtk-4-1\n' >&2
  exit 1
}

mkdir -p "$BIN_HOME" "$APPLICATIONS_DIR"
ln -sf "$APP_DIR/run.sh" "$BIN_HOME/daily-score-tracker"

cat > "$DESKTOP_FILE" <<EOF
[Desktop Entry]
Type=Application
Name=Daily Score Tracker
GenericName=Daily Score Tracker
Comment=Record, calculate, visualize, and analyze your daily score
Exec=$APP_DIR/run.sh
Icon=$ICON_FILE
Terminal=false
Categories=Utility;
StartupNotify=true
StartupWMClass=$APP_ID
Keywords=score;daily;habit;tracker;analytics;
EOF

chmod +x "$APP_DIR/run.sh" "$APP_DIR/install.sh" "$APP_DIR/uninstall.sh"

if command -v desktop-file-validate >/dev/null 2>&1; then
  desktop-file-validate "$DESKTOP_FILE"
fi
if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database "$APPLICATIONS_DIR" >/dev/null 2>&1 || true
fi
printf 'Installed Daily Score Tracker launcher.\n'
printf 'Launch from the application menu or run: %s/daily-score-tracker\n' "$BIN_HOME"
printf 'Data directory: %s\n' "${XDG_DATA_HOME:-$HOME/.local/share}/daily-score-tracker"
