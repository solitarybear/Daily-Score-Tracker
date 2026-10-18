# Daily Score Tracker — Project Instructions

## Purpose

Native Ubuntu desktop daily score tracker. Python 3.12 + PyGObject + GTK4 + libadwaita, SQLite persistence, Cairo charts. No third-party pip runtime dependencies. All data is local.

## Commands

- Run app: `./run.sh`
- Smoke test (requires a display): `timeout 30s .venv/bin/python -m daily_score --smoke-test`
- Tests: `.venv/bin/python -m pytest -q`
- Compile check: `.venv/bin/python -m compileall -q daily_score`
- Install user launcher: `./install.sh`
- Remove launcher only: `./uninstall.sh`
- Custom test DB: `DAILY_SCORE_DB=/tmp/test.db ./run.sh`

The venv is `.venv` and must be created with `--system-site-packages` so it can import system PyGObject/GTK.

## Architecture

- `daily_score/core/`: pure config models, defaults, scoring, validation, dates.
- `daily_score/data/`: SQLite database, repository, versioning, backup/export.
- `daily_score/analytics/`: summaries, series, metrics, habits, correlations.
- `daily_score/ui/`: GTK views, widgets, dialogs, Cairo charts, CSS.
- `tests/`: pytest unit/integration tests; helpers in `tests/helpers.py`.

## Invariants

- Section weights must total exactly 100.
- Each section's activity points must equal the section weight.
- Never silently normalize weights. Scaling and point distribution are explicit user actions.
- Never treat missing activity values as completed. Missing values set `complete=false`; explicitly recorded “not done” values are distinct.
- Scores are clamped to 0–100.
- Past entries keep their original scoring version unless the user explicitly runs “Recalculate all history”.
- Scoring calculations stay pure and independently testable.
- All dates stored in SQLite are ISO dates; display formatting is user-configurable.

## UI Notes

- GTK 4.14 and libadwaita 1.5 are the target APIs.
- Use libadwaita theme color variables in `ui/style.css`; verify light and dark modes.
- Charts are custom Cairo drawing areas; they query `Adw.StyleManager` for dark mode.
- Activities are edited in-place on the dashboard; avoid unnecessary modal dialogs for daily logging.
- Use `Adw.ToastOverlay` for short success/error notices and `Adw.AlertDialog` for confirmations.
- The main window opens Settings as a separate window. Recreate it if closed so settings reflect the active config.

## Persistence / Migration

- Schema is created in `daily_score/data/database.py`.
- The current schema version is 1 and is stored in `meta.schema_version`.
- New schema changes require a migration path and backup/restore tests.
- `daily_entries.score_json` is a snapshot; keep it stable for analytics.
- Config snapshots are immutable; publishing inserts a new `config_versions` row.

## Testing Rules

- Run the full test suite after touching scoring, persistence, versioning, backup, or analytics.
- Run the smoke test after UI changes.
- Test scoring edge cases: missing, false, zero, negative, NaN, capped values, zero targets, acceptable intervals, disabled sections, off-schedule activities.
- Test historical version retention and explicit recalculation.
- Do not claim a test or build passed unless it was run and the output was observed.

## Packaging / Environment Gotchas

- `~/.local/share/icons` is root-owned on this machine; do not use `sudo`. The launcher uses the project-local SVG icon by absolute path.
- The `~/.local/bin/daily-score-tracker` symlink resolves through `readlink -f` in `run.sh`.
- The launcher desktop entry points to the absolute project path; rerun `install.sh` if the project moves.
- Do not delete the runtime database at `~/.local/share/daily-score-tracker/daily_score.db` during tests; use `DAILY_SCORE_DB` with a temporary path.
- Keep the launcher/icon paths in `install.sh`, `uninstall.sh`, and `packaging/*.desktop.in` consistent.

## Git

- Check `git status` and review the diff before committing.
- Do not commit `.venv`, databases, caches, backups, exports, or secrets.
- Commit only after tests and smoke checks pass.
- Do not push without explicit permission.
