from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

SCHEMA_VERSION = 1
APP_DATABASE_ID = "daily-score-tracker"

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS config_versions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    effective_from TEXT NOT NULL,
    label TEXT NOT NULL,
    snapshot_json TEXT NOT NULL,
    is_active INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS daily_entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    entry_date TEXT NOT NULL UNIQUE,
    config_version_id INTEGER NOT NULL REFERENCES config_versions(id),
    notes TEXT NOT NULL DEFAULT '',
    score_json TEXT NOT NULL,
    total REAL NOT NULL,
    available REAL NOT NULL,
    complete INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS activity_entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    daily_entry_id INTEGER NOT NULL REFERENCES daily_entries(id) ON DELETE CASCADE,
    activity_id TEXT NOT NULL,
    completed INTEGER,
    value REAL,
    note TEXT NOT NULL DEFAULT '',
    meta_json TEXT NOT NULL DEFAULT '{}',
    updated_at TEXT NOT NULL,
    UNIQUE(daily_entry_id, activity_id)
);

CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    notes TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'queued',
    created_at TEXT NOT NULL,
    completed_at TEXT,
    completed_date TEXT
);

CREATE INDEX IF NOT EXISTS idx_daily_entries_date ON daily_entries(entry_date);
CREATE INDEX IF NOT EXISTS idx_activity_entries_entry ON activity_entries(daily_entry_id);
CREATE INDEX IF NOT EXISTS idx_config_versions_active ON config_versions(is_active);
CREATE INDEX IF NOT EXISTS idx_tasks_status ON tasks(status);
"""


def default_data_dir() -> Path:
    override = os.environ.get("DAILY_SCORE_DATA_DIR")
    if override:
        return Path(override).expanduser()
    base = os.environ.get("XDG_DATA_HOME")
    if base:
        return Path(base).expanduser() / "daily-score-tracker"
    return Path.home() / ".local" / "share" / "daily-score-tracker"


def default_database_path() -> Path:
    override = os.environ.get("DAILY_SCORE_DB")
    if override:
        return Path(override).expanduser()
    return default_data_dir() / "daily_score.db"


class DatabaseError(RuntimeError):
    pass


class Database:
    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path).expanduser() if path else default_database_path()
        if str(self.path) != ":memory:":
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(
            str(self.path),
            timeout=10,
            isolation_level=None,
        )
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.execute("PRAGMA busy_timeout = 10000")
        if str(self.path) != ":memory:":
            self.conn.execute("PRAGMA journal_mode = WAL")
        self.migrate()

    def migrate(self) -> None:
        try:
            self.conn.executescript(SCHEMA)
            current = self.meta_get("schema_version")
            if current is None:
                self.meta_set("schema_version", str(SCHEMA_VERSION))
            elif int(current) > SCHEMA_VERSION:
                raise DatabaseError(
                    "The database was created by a newer version of Daily Score Tracker."
                )
            if self.meta_get("app_id") is None:
                self.meta_set("app_id", APP_DATABASE_ID)
        except sqlite3.Error as error:
            raise DatabaseError(f"Could not initialize the database: {error}") from error

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        try:
            self.conn.execute("BEGIN IMMEDIATE")
        except sqlite3.Error as error:
            raise DatabaseError(f"Could not start a database transaction: {error}") from error
        try:
            yield self.conn
        except Exception:
            self.conn.rollback()
            raise
        else:
            self.conn.commit()

    def meta_get(self, key: str) -> str | None:
        row = self.conn.execute(
            "SELECT value FROM meta WHERE key = ?", (key,)
        ).fetchone()
        return str(row["value"]) if row else None

    def meta_set(self, key: str, value: str) -> None:
        self.conn.execute(
            "INSERT INTO meta(key, value) VALUES(?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )

    def close(self) -> None:
        try:
            self.conn.close()
        except sqlite3.Error:
            pass

    def __enter__(self) -> Database:
        return self

    def __exit__(self, *_args: object) -> None:
        self.close()
