# Daily Score Tracker

[![Tests](https://github.com/solitarybear/Daily-Score-Tracker/actions/workflows/tests.yml/badge.svg)](https://github.com/solitarybear/Daily-Score-Tracker/actions/workflows/tests.yml)

A GTK4/libadwaita desktop app for Linux that turns a daily routine into a score out of 100. You log activities (study time, sleep, exercise, habits), the app scores them against a configurable, versioned policy, and charts the trends. Everything runs offline and is stored in a local SQLite database.

## Screenshots

| Dashboard | Analytics |
|---|---|
| ![Dashboard](docs/screenshots/dashboard.png) | ![Analytics](docs/screenshots/analytics.png) |
| **History** | **Settings** |
| ![History](docs/screenshots/history.png) | ![Settings](docs/screenshots/settings.png) |

Screenshots use generated demo data. Regenerate them with `.venv/bin/python scripts/take_screenshots.py` (add `--light` for the light theme); it uses a temporary database and never touches your own.

## Features

- Daily dashboard with a score ring, section breakdown, completeness status, notes, and direct logging.
- Configurable sections, weights, activities, targets, schedules, scoring methods, colors, and analytics metrics.
- Binary, percentage-of-target, duration, acceptable-interval, and obligation scoring.
- Configurable study, sleep, exercise, discipline, diet, family-call, and obligation tracking.
- Obligation task queue where completing a task or logging at least one hour awards points once.
- Daily trend charts, study/sleep/exercise trends, section performance, habit completion, weekly/monthly averages, heatmap, and correlations.
- Light, dark, and system themes.
- Local SQLite persistence, scoring-version history, database backup/restore, JSON export, and CSV export.
- GTK4/libadwaita interface with keyboard shortcuts, empty states, tooltips, and error reporting.
- A user-local desktop launcher and application icon. No `sudo` is required.

## Requirements

Developed and tested on Ubuntu 24.04 with:

- Python 3.12
- GTK 4.14
- libadwaita 1.5
- PyGObject and pycairo
- SQLite 3.45
- pytest 7.4 for the test suite

GTK bindings come from the distribution rather than pip:

```bash
sudo apt install python3-gi python3-gi-cairo gir1.2-gtk-4.0 gir1.2-adw-1 sqlite3
```

The project venv is created with `--system-site-packages` so it can use the distro's PyGObject, which is a compiled package that is awkward to build inside an isolated venv. There are no third-party runtime dependencies, and the app makes no network requests.

## Install and launch

From the repository root:

```bash
./install.sh
```

This creates/uses `.venv`, validates that GTK can be imported, creates `~/.local/bin/daily-score-tracker`, and installs a desktop entry in `~/.local/share/applications`. It does not use `sudo` and does not delete data.

Launch from the Ubuntu application menu, or run:

```bash
daily-score-tracker
```

Development launch:

```bash
./run.sh
```

The launcher points at the cloned repository, so rerun `./install.sh` if you move it. To remove the launcher and icon but keep your data:

```bash
./uninstall.sh
```

## First use

1. Open the app and log today's activities from the dashboard.
2. Header badges show `Not logged`, `Incomplete`, or `Complete`. Missing inputs are not silently treated as completed.
3. Click a section's note icon to attach a note to an individual activity.
4. Use the date arrows, calendar button, or History page to edit another day.
5. Open **Settings → Scoring** to edit the scoring policy. Publishing creates a new scoring version.
6. Open **Settings → Data** to back up, restore, export, or recalculate history.

## Scoring policy

The final score is bounded between 0 and 100:

```text
daily score = earned points / available points × 100
```

Available points are normally 100. They are lower when a section, activity, or scheduled day is disabled; the score is then explicitly scaled to 100 rather than pretending the unavailable points were earned.

Default sections:

| Section | Points |
|---|---:|
| Study & Work | 60 |
| Sleep | 12 |
| Exercise | 8 |
| Discipline | 7 |
| Diet | 5 |
| Family Calls | 5 |
| Obligations | 3 |
| **Total** | **100** |

Weights are never normalized behind the user's back. The app refuses to publish a configuration unless section weights total exactly 100 and each section's activity points add up to its section weight; Settings shows the remaining budget while editing.

### Study and work

Study points are allocated across Machine Learning, DSA, and Project/work:

- Machine Learning: 15 points, target 2 hours
- DSA: 30 points, target 4 hours
- Project/work: 15 points, target 2 hours

The “Focused” total on the dashboard is derived from these duration activities, not entered a second time. Enter each block of time in only one category to avoid double-counting. The app does not currently detect overlapping time blocks because it stores per-category durations rather than start/end timestamps.

### Sleep

- Sleep duration: 8 points, target 8 hours, full credit between 7 and 9 hours.
- Slept at planned time: 4 points, binary.

Bedtime and wake time are recorded with the duration value, so duration and schedule consistency remain distinct.

### Other sections

- Exercise: push-ups and squats, each 4 points with editable repetition targets.
- Discipline: seven editable binary items, including expense recording. Disable the item if it is not part of your routine.
- Diet: five editable binary meal items with optional notes.
- Family Calls: one 5-point binary planned call with notes.
- Obligations: one 3-point activity; completing a queued task or recording at least 60 minutes gets full credit, and multiple tasks cannot award points twice on the same day.

### Scoring methods

- **Binary:** full points for done, zero for not done.
- **Percentage of target:** proportional credit, capped at the activity's maximum.
- **Duration:** proportional or acceptable-interval credit. Values are capped safely and invalid/zero targets do not crash scoring.
- **Obligation:** full points for a completed queued task or the configured minutes, otherwise proportional minutes.

Missing inputs produce a provisional score and an `Incomplete` badge. A recorded “not done” value and an unrecorded value are different states. Analytics exclude incomplete days from averages and treat days with no saved entry as gaps, never as zero-score days.

## Scoring versions and history

Publishing scoring changes creates a new version with an effective date. Saved days keep the version they were recorded with, so changing future weights does not silently rewrite history. New entries use the version effective on their date.

**Settings → Data → Recalculate all history** is an explicit destructive action that applies the active version to every saved day. A confirmation is required. The Data page also displays the scoring-version history.

## Data, backup, and export

Default data locations:

- Database: `~/.local/share/daily-score-tracker/daily_score.db`
- Safety backups: `~/.local/share/daily-score-tracker/backups/`

Honors `XDG_DATA_HOME`. For isolated testing:

```bash
DAILY_SCORE_DB=/tmp/daily-score-test.db ./run.sh
```

Backup is a complete SQLite copy. Restore validates the selected database before replacing data and creates a timestamped safety backup first. JSON export contains scoring versions, daily values, computed scores, and tasks. CSV export contains daily summaries for spreadsheets.

## Tests

```bash
.venv/bin/python -m pytest -q
```

The scoring, persistence, and analytics tests do not import GTK, so they run in CI on a plain Python install (see `.github/workflows/tests.yml`). Coverage includes:

- every scoring method and edge cases (zero targets, caps, missing values, unacceptable intervals, schedules, disabled sections)
- configuration validation and weight/allocation invariants
- SQLite persistence, historical edits, scoring versions, recalculation, and task deduplication
- backup, restore, JSON/CSV export, and invalid restore rejection
- analytics summaries, gaps, metrics, habits, correlations, and comparisons
- date boundary and cross-midnight sleep calculations

The UI smoke test needs a display and the GTK packages above:

```bash
timeout 30s .venv/bin/python -m daily_score --smoke-test
```

## Keyboard shortcuts

| Shortcut | Action |
|---|---|
| `Ctrl+1` | Dashboard |
| `Ctrl+2` | Analytics |
| `Ctrl+3` | History |
| `Ctrl+,` | Settings |
| `Ctrl+Left` | Previous day |
| `Ctrl+Right` | Next day |
| `Ctrl+T` | Today |
| `Ctrl+Q` | Quit |

## Architecture

```text
daily_score/
  app.py                 application lifecycle, CSS, command line
  core/
    models.py            config/value dataclasses and JSON serialization
    defaults.py          initial editable scoring configuration
    scoring.py           pure scoring calculations and score breakdown objects
    validation.py        configuration invariants
    dates.py             logical day, sleep duration, date formatting
  data/
    database.py          SQLite connection, schema, transactions
    repository.py        entries, scoring versions, tasks, preferences
    backup.py            validated backup/restore and JSON/CSV export
  analytics/
    service.py           summaries, series, metrics, habits, correlations
  ui/
    window.py            main window, navigation, theme, actions
    dashboard.py         daily editor and score dashboard
    analytics_view.py    charts and breakdowns
    history_view.py      heatmap and saved-day browser
    settings_view.py     scoring, general, data, and about settings
    widgets.py           activity inputs, section cards, task queue
    charts.py            Cairo score ring, trend chart, heatmap
    style.css            light/dark-compatible styling
tests/                    pytest unit and integration tests
scripts/                  screenshot generator (demo data)
assets/                   application icon
packaging/                desktop entry template
```

The UI, scoring, persistence, and analytics layers are separate. Scoring functions are pure and independently tested; the UI only collects values and renders returned breakdowns.

See [docs/architecture.md](docs/architecture.md) for the data model and flows.

## Troubleshooting

- **`ImportError: cannot import name ... from gi.repository`**: install `gir1.2-gtk-4.0` and `gir1.2-adw-1`, then recreate the venv with `python3 -m venv --system-site-packages .venv`.
- **Launcher does nothing**: confirm `~/.local/bin/daily-score-tracker --smoke-test` works. The desktop entry stores the repository's absolute path, so rerun `./install.sh` after moving it.
- **No icon in the app menu**: the desktop entry uses the absolute icon path in `assets/`. Re-run `./install.sh` if the project moved.
- **Database error**: back up the database file first. Restore a known-good backup from Settings → Data. Safety backups are under the data directory.
- **Wayland/X11**: the app runs under both via GTK4. A display server is required.
- **Data reset**: close the app, then remove `~/.local/share/daily-score-tracker/`. This deletes all scores and backups.

## Known limitations

- Overlapping study time blocks are not detected automatically; the app stores per-category durations.
- Correlations are descriptive only and do not establish causation.
- Restore imports SQLite backups. JSON is exported for portability, but JSON is not imported back into the app.
- The launcher is user-local and source-linked; there is no `.deb` package yet.
- Analytics exclude incomplete days from averages by design and show them distinctly in the heatmap and trends.

## License

[MIT](LICENSE)
