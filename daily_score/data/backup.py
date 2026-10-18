from __future__ import annotations

import csv
import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any

from daily_score.data.database import APP_DATABASE_ID, DatabaseError
from daily_score.data.repository import Repository, utc_now

REQUIRED_TABLES = {
    "meta",
    "config_versions",
    "daily_entries",
    "activity_entries",
    "tasks",
}


def _open_read_only(path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    return connection


def validate_database_file(path: str | Path) -> tuple[bool, str]:
    target = Path(path).expanduser()
    if not target.is_file():
        return False, "The selected file does not exist."
    try:
        connection = _open_read_only(target)
    except sqlite3.Error as error:
        return False, f"The selected file is not a readable SQLite database: {error}"
    try:
        tables = {
            str(row["name"])
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
        missing = REQUIRED_TABLES - tables
        if missing:
            return False, "This is not a Daily Score Tracker database."
        row = connection.execute(
            "SELECT value FROM meta WHERE key = 'app_id'"
        ).fetchone()
        if not row or str(row["value"]) != APP_DATABASE_ID:
            return False, "The database does not belong to Daily Score Tracker."
        count = connection.execute(
            "SELECT COUNT(*) AS count FROM config_versions"
        ).fetchone()
        if not count or int(count["count"]) == 0:
            return False, "The database has no scoring configuration."
        return True, "Database is valid."
    except sqlite3.Error as error:
        return False, f"Could not validate the database: {error}"
    finally:
        connection.close()


def backup_database(repo: Repository, destination: str | Path) -> Path:
    target = Path(destination).expanduser()
    if target.resolve() == repo.db_path.resolve():
        raise ValueError("The backup cannot overwrite the live database.")
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        with sqlite3.connect(str(target)) as destination_connection:
            repo.db.conn.backup(destination_connection)
    except sqlite3.Error as error:
        raise DatabaseError(f"Could not create the backup: {error}") from error
    valid, message = validate_database_file(target)
    if not valid:
        raise DatabaseError(message)
    return target


def restore_database(repo: Repository, source: str | Path) -> Path:
    source_path = Path(source).expanduser()
    valid, message = validate_database_file(source_path)
    if not valid:
        raise ValueError(message)
    backup_dir = repo.db_path.parent / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    safety_path = backup_dir / f"pre-restore-{stamp}.db"
    backup_database(repo, safety_path)
    try:
        source_connection = _open_read_only(source_path)
        try:
            source_connection.backup(repo.db.conn)
        finally:
            source_connection.close()
        repo.db.migrate()
        repo._active_cache = None
        repo._ensure_config()
    except Exception as error:
        try:
            rollback_connection = _open_read_only(safety_path)
            try:
                rollback_connection.backup(repo.db.conn)
            finally:
                rollback_connection.close()
        except Exception:
            pass
        raise DatabaseError(
            f"Restore failed and the safety backup is at {safety_path}: {error}"
        ) from error
    return safety_path


def export_json(repo: Repository, destination: str | Path) -> Path:
    target = Path(destination).expanduser()
    target.parent.mkdir(parents=True, exist_ok=True)
    config_rows = repo.db.conn.execute(
        "SELECT * FROM config_versions ORDER BY id ASC"
    ).fetchall()
    configs: list[dict[str, Any]] = []
    for row in config_rows:
        configs.append(
            {
                "id": int(row["id"]),
                "created_at": str(row["created_at"]),
                "effective_from": str(row["effective_from"]),
                "label": str(row["label"]),
                "is_active": bool(row["is_active"]),
                "snapshot": json.loads(str(row["snapshot_json"])),
            }
        )
    entries: list[dict[str, Any]] = []
    for entry in repo.all_entries():
        values = repo.values_for_date(entry.entry_date)
        entries.append(
            {
                "id": entry.id,
                "entry_date": entry.entry_date.isoformat(),
                "config_version_id": entry.config_version_id,
                "notes": entry.notes,
                "created_at": entry.created_at,
                "updated_at": entry.updated_at,
                "score": entry.score.to_dict(),
                "values": {
                    activity_id: value.to_dict()
                    for activity_id, value in values.items()
                },
            }
        )
    tasks = [
        {
            "id": task.id,
            "title": task.title,
            "notes": task.notes,
            "status": task.status,
            "created_at": task.created_at,
            "completed_at": task.completed_at,
            "completed_date": task.completed_date.isoformat()
            if task.completed_date
            else None,
        }
        for task in repo.list_tasks(include_completed=True)
    ]
    meta = {
        str(row["key"]): str(row["value"])
        for row in repo.db.conn.execute("SELECT * FROM meta ORDER BY key").fetchall()
    }
    payload = {
        "app_id": APP_DATABASE_ID,
        "schema_version": 1,
        "exported_at": utc_now(),
        "meta": meta,
        "config_versions": configs,
        "daily_entries": entries,
        "tasks": tasks,
    }
    with target.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2, ensure_ascii=False)
        handle.write("\n")
    return target


def export_csv(repo: Repository, destination: str | Path) -> Path:
    target = Path(destination).expanduser()
    target.parent.mkdir(parents=True, exist_ok=True)
    entries = repo.all_entries()
    fieldnames = [
        "date",
        "score",
        "complete",
        "earned",
        "available",
        "missing_points",
        "config_version_id",
        "notes",
    ]
    with target.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for entry in entries:
            writer.writerow(
                {
                    "date": entry.entry_date.isoformat(),
                    "score": f"{entry.score.total:.2f}",
                    "complete": "yes" if entry.score.complete else "no",
                    "earned": f"{entry.score.earned:.2f}",
                    "available": f"{entry.score.available:.2f}",
                    "missing_points": f"{entry.score.missing_points:.2f}",
                    "config_version_id": entry.config_version_id,
                    "notes": entry.notes,
                }
            )
    return target
