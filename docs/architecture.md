# Architecture

## Goals

Daily Score Tracker is a local-first Ubuntu desktop app. The design keeps scoring logic independent of GTK so that every rule can be tested without a display, and keeps historical records tied to the scoring version that produced them.

## Layers

### Core (`daily_score/core`)

- `models.py` defines `AppConfig`, `Section`, `Activity`, and `ActivityValue`. Configuration is serialized as versioned JSON snapshots.
- `defaults.py` defines the initial editable scoring model.
- `scoring.py` contains pure functions. `score_activity()` scores one activity and `score_day()` returns a complete `DailyScore` breakdown with section and activity contributions.
- `validation.py` enforces configuration invariants:
  - section weights total 100
  - activity points per section equal the section weight
  - unique IDs, valid methods/input types, valid targets and intervals
  - valid day boundary, formats, units, and schedules
- `dates.py` handles the configurable logical day, cross-midnight sleep durations, display formats, and duration formatting.
- `ids.py` creates stable, unique section/activity IDs.

### Persistence (`daily_score/data`)

SQLite is the source of truth.

Tables:

- `meta`: app/schema identifiers, active config version, UI preferences.
- `config_versions`: immutable JSON scoring snapshots with creation date, effective date, label, and active flag.
- `daily_entries`: one row per saved date, the scoring version used, notes, and a complete computed score JSON snapshot.
- `activity_entries`: per-day activity input values, completed flags, notes, and metadata (for example bedtime/wake time).
- `tasks`: the global queued-obligation list, including completion date.

`Repository` exposes daily saves, historical edits, config publishing, explicit full-history recalculation, task operations, and preferences. `Database` owns schema creation, WAL mode, foreign keys, timeouts, and transactions.

Backups use SQLite's online backup API. Restore validates the source database, creates a timestamped safety backup, replaces the live data, and re-runs schema checks. JSON and CSV exports are generated from repository data.

### Analytics (`daily_score/analytics`)

`AnalyticsService` reads saved entries and derives:

- daily score series with explicit gaps for unrecorded days
- summaries using complete days only
- previous-period comparison
- section performance
- study/sleep/exercise metric series and targets
- binary habit completion rates
- weekly and monthly averages
- Pearson correlations with sample size
- heatmap data

Missing entries are never converted to zero. Incomplete entries remain visible in trend charts and heatmaps but are excluded from averages.

### UI (`daily_score/ui`)

- `window.py` owns the main window, view stack, header menu, theme application, and settings window.
- `dashboard.py` loads a date, builds inputs from the applicable scoring version, saves changes, refreshes the score breakdown, and owns the obligation queue interactions.
- `widgets.py` provides binary, numeric, duration, sleep, note, section, task-queue, summary, and progress widgets.
- `charts.py` draws the score ring, trend chart, and calendar heatmap with Cairo. Charts query the current style manager dark state for colors and support hover tooltips.
- `settings_view.py` edits a draft configuration. It provides validation, weight/allocation editing, explicit scaling/distribution helpers, live preview before publishing, backup/restore/export, version history, and history recalculation.
- `dialogs.py` contains the activity editor with method/input compatibility checks and schedule editing.
- `style.css` uses libadwaita theme colors so light and dark themes remain consistent.

## Save flow

1. The dashboard loads the saved entry for a date.
2. If the entry exists, its immutable `config_version_id` is used. Otherwise the version effective on that date is selected.
3. Activity widgets update an in-memory `ActivityValue` map.
4. `Repository.save_day()` filters values to the selected config, calls `score_day()`, stores inputs, and stores the new score JSON atomically.
5. The dashboard updates the ring, section cards, completeness badge, and totals without rebuilding every widget.

## Scoring invariants

- Section weights sum to 100 in the active configuration.
- Every section's activity points sum to its weight, even if some activities are disabled; disabled or off-schedule points reduce available points and the final score is scaled to 100.
- Missing activity values are `status=missing`, earn zero in the provisional score, and set `complete=false`.
- Explicitly recorded “not done” values are `status=recorded` and earn zero without marking the day incomplete.
- A day is complete only when every enabled, scheduled activity has a recorded value.
- Scores are clamped to `[0, 100]`.

## Versioning

Publishing settings creates a new immutable config version effective on the publish date. Existing daily entries retain their version. This makes old scores reproducible even after weights or targets change.

`Recalculate all history` is the only operation that rewrites historical score snapshots. It is explicit, confirmed, and logged to the UI.

## Extension points

To add a new scoring method:

1. Add the method to `METHODS` in `core/models.py` and UI labels.
2. Extend `score_activity()` with a pure calculation and status handling.
3. Add validation for its inputs.
4. Add unit tests for normal, capped, zero-target, and missing-data cases.
5. Add an input widget or reuse an existing one.
6. Document its semantics in README and this file.

To add a new analytics metric, assign an `Activity.metric` value in the config and add the corresponding series/card to `AnalyticsService` and the analytics view.

## Testing

`pytest` unit tests cover scoring, validation, dates, and analytics. Integration tests use a temporary on-disk SQLite database to cover persistence, versioning, tasks, backup/restore, and exports. UI smoke testing is performed by briefly creating the main window, settings pages, and dialogs with a temporary database.
