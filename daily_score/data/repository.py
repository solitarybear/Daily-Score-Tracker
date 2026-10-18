from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from daily_score.core.defaults import default_config
from daily_score.core.models import Activity, ActivityValue, AppConfig, Section
from daily_score.core.scoring import DailyScore, score_day
from daily_score.core.validation import error_messages, validate_config
from daily_score.data.database import Database, DatabaseError


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass
class DayEntry:
    id: int
    entry_date: date
    config_version_id: int
    notes: str
    score: DailyScore
    created_at: str
    updated_at: str


@dataclass
class ConfigVersion:
    id: int
    created_at: str
    effective_from: date
    label: str
    config: AppConfig
    is_active: bool


@dataclass
class Task:
    id: int
    title: str
    notes: str
    status: str
    created_at: str
    completed_at: str | None
    completed_date: date | None


class Repository:
    def __init__(self, path: str | Path | None = None, seed: bool = True) -> None:
        self.db = Database(path)
        self._active_cache: tuple[int, AppConfig] | None = None
        if seed:
            self._ensure_config()

    @property
    def db_path(self) -> Path:
        return self.db.path

    def _ensure_config(self) -> None:
        row = self.db.conn.execute(
            "SELECT COUNT(*) AS count FROM config_versions"
        ).fetchone()
        if not row or int(row["count"]) == 0:
            config = default_config()
            version_id = self._insert_config(
                config,
                label="Default scoring",
                effective_from=date(1970, 1, 1),
                active=True,
            )
            self.db.meta_set("active_config_version", str(version_id))
            self.db.meta_set("app_id", "daily-score-tracker")
            return

        active = self.db.conn.execute(
            "SELECT id FROM config_versions WHERE is_active = 1 ORDER BY id DESC LIMIT 1"
        ).fetchone()
        if not active:
            latest = self.db.conn.execute(
                "SELECT id FROM config_versions ORDER BY id DESC LIMIT 1"
            ).fetchone()
            if latest:
                self.activate_config(int(latest["id"]))

    def _insert_config(
        self,
        config: AppConfig,
        label: str,
        effective_from: date,
        active: bool,
    ) -> int:
        if active:
            self.db.conn.execute("UPDATE config_versions SET is_active = 0")
        cursor = self.db.conn.execute(
            "INSERT INTO config_versions(created_at, effective_from, label, snapshot_json, is_active) "
            "VALUES(?, ?, ?, ?, ?)",
            (
                utc_now(),
                effective_from.isoformat(),
                label,
                config.to_json(),
                1 if active else 0,
            ),
        )
        return int(cursor.lastrowid)

    def _config_row(self, version_id: int) -> sqlite3.Row | None:
        return self.db.conn.execute(
            "SELECT * FROM config_versions WHERE id = ?", (version_id,)
        ).fetchone()

    def _config_from_row(self, row: sqlite3.Row) -> AppConfig:
        try:
            return AppConfig.from_json(str(row["snapshot_json"]))
        except (ValueError, TypeError, json.JSONDecodeError) as error:
            raise DatabaseError(
                f"Scoring version {row['id']} is corrupt: {error}"
            ) from error

    def _version_from_row(self, row: sqlite3.Row) -> ConfigVersion:
        return ConfigVersion(
            id=int(row["id"]),
            created_at=str(row["created_at"]),
            effective_from=date.fromisoformat(str(row["effective_from"])),
            label=str(row["label"]),
            config=self._config_from_row(row),
            is_active=bool(row["is_active"]),
        )

    def active_config_id(self) -> int:
        value = self.db.meta_get("active_config_version")
        if value:
            try:
                version_id = int(value)
            except ValueError:
                version_id = 0
            if version_id and self._config_row(version_id):
                return version_id
        row = self.db.conn.execute(
            "SELECT id FROM config_versions WHERE is_active = 1 ORDER BY id DESC LIMIT 1"
        ).fetchone()
        if row:
            return int(row["id"])
        row = self.db.conn.execute(
            "SELECT id FROM config_versions ORDER BY id DESC LIMIT 1"
        ).fetchone()
        if not row:
            raise DatabaseError("No scoring configuration exists")
        return int(row["id"])

    def active_config(self) -> AppConfig:
        if self._active_cache and self._active_cache[0] == self.active_config_id():
            return self._active_cache[1]
        version_id = self.active_config_id()
        row = self._config_row(version_id)
        if not row:
            raise DatabaseError("Active scoring configuration is missing")
        config = self._config_from_row(row)
        self._active_cache = (version_id, config)
        return config

    def config_for_version(self, version_id: int) -> AppConfig | None:
        row = self._config_row(version_id)
        return self._config_from_row(row) if row else None

    def config_version(self, version_id: int) -> ConfigVersion | None:
        row = self._config_row(version_id)
        return self._version_from_row(row) if row else None

    def config_for_date(self, value: date) -> tuple[int, AppConfig]:
        row = self.db.conn.execute(
            "SELECT * FROM config_versions WHERE effective_from <= ? "
            "ORDER BY effective_from DESC, id DESC LIMIT 1",
            (value.isoformat(),),
        ).fetchone()
        if row:
            return int(row["id"]), self._config_from_row(row)
        version_id = self.active_config_id()
        config = self.config_for_version(version_id)
        if not config:
            raise DatabaseError("No scoring configuration is available")
        return version_id, config

    def config_history(self) -> list[ConfigVersion]:
        rows = self.db.conn.execute(
            "SELECT * FROM config_versions ORDER BY effective_from DESC, id DESC"
        ).fetchall()
        return [self._version_from_row(row) for row in rows]

    def publish_config(
        self,
        config: AppConfig,
        label: str = "Scoring updated",
        effective_from: date | None = None,
    ) -> int:
        errors = error_messages(validate_config(config))
        if errors:
            raise ValueError("\n".join(errors))
        effective = effective_from or date.today()
        with self.db.transaction():
            version_id = self._insert_config(
                config, label=label, effective_from=effective, active=True
            )
            self.db.meta_set("active_config_version", str(version_id))
        self._active_cache = None
        return version_id

    def activate_config(self, version_id: int) -> None:
        if not self._config_row(version_id):
            raise ValueError("Scoring version does not exist")
        with self.db.transaction():
            self.db.conn.execute("UPDATE config_versions SET is_active = 0")
            self.db.conn.execute(
                "UPDATE config_versions SET is_active = 1 WHERE id = ?",
                (version_id,),
            )
            self.db.meta_set("active_config_version", str(version_id))
        self._active_cache = None

    def _entry_row(
        self, value: date, conn: sqlite3.Connection | None = None
    ) -> sqlite3.Row | None:
        connection = conn or self.db.conn
        return connection.execute(
            "SELECT * FROM daily_entries WHERE entry_date = ?", (value.isoformat(),)
        ).fetchone()

    def _entry_from_row(self, row: sqlite3.Row) -> DayEntry:
        try:
            score = DailyScore.from_dict(json.loads(str(row["score_json"])))
        except (ValueError, TypeError, json.JSONDecodeError) as error:
            raise DatabaseError(
                f"Stored score for {row['entry_date']} is corrupt: {error}"
            ) from error
        return DayEntry(
            id=int(row["id"]),
            entry_date=date.fromisoformat(str(row["entry_date"])),
            config_version_id=int(row["config_version_id"]),
            notes=str(row["notes"]),
            score=score,
            created_at=str(row["created_at"]),
            updated_at=str(row["updated_at"]),
        )

    def get_entry(self, value: date) -> DayEntry | None:
        row = self._entry_row(value)
        return self._entry_from_row(row) if row else None

    def _values_for_entry(
        self, entry_id: int, conn: sqlite3.Connection | None = None
    ) -> dict[str, ActivityValue]:
        connection = conn or self.db.conn
        rows = connection.execute(
            "SELECT * FROM activity_entries WHERE daily_entry_id = ?", (entry_id,)
        ).fetchall()
        values: dict[str, ActivityValue] = {}
        for row in rows:
            completed = row["completed"]
            try:
                meta = json.loads(str(row["meta_json"] or "{}"))
            except json.JSONDecodeError:
                meta = {}
            values[str(row["activity_id"])] = ActivityValue(
                completed=bool(completed) if completed is not None else None,
                value=float(row["value"]) if row["value"] is not None else None,
                note=str(row["note"] or ""),
                meta=meta if isinstance(meta, dict) else {},
            )
        return values

    def values_for_date(self, value: date) -> dict[str, ActivityValue]:
        entry = self.get_entry(value)
        if not entry:
            return {}
        return self._values_for_entry(entry.id)

    def _save_day_conn(
        self,
        conn: sqlite3.Connection,
        value: date,
        values: dict[str, ActivityValue],
        notes: str,
        config_version_id: int | None = None,
    ) -> DailyScore:
        row = self._entry_row(value, conn)
        now = utc_now()
        if row:
            entry_id = int(row["id"])
            version_id = config_version_id or int(row["config_version_id"])
            created_at = str(row["created_at"])
        else:
            entry_id = 0
            version_id = config_version_id or self.config_for_date(value)[0]
            created_at = now

        config = self.config_for_version(version_id)
        if not config:
            version_id = self.active_config_id()
            config = self.config_for_version(version_id)
        if not config:
            raise DatabaseError("Cannot save the day: no scoring configuration exists")

        allowed_ids = {activity.id for _, activity in config.all_activities()}
        filtered = {
            activity_id: activity_value
            for activity_id, activity_value in values.items()
            if activity_id in allowed_ids
        }
        score = score_day(value, config, filtered, notes)
        payload = json.dumps(score.to_dict(), separators=(",", ":"), ensure_ascii=False)

        if row:
            conn.execute(
                "UPDATE daily_entries SET config_version_id = ?, notes = ?, score_json = ?, "
                "total = ?, available = ?, complete = ?, updated_at = ? WHERE id = ?",
                (
                    version_id,
                    notes,
                    payload,
                    score.total,
                    score.available,
                    1 if score.complete else 0,
                    now,
                    entry_id,
                ),
            )
        else:
            cursor = conn.execute(
                "INSERT INTO daily_entries(entry_date, config_version_id, notes, score_json, "
                "total, available, complete, created_at, updated_at) "
                "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    value.isoformat(),
                    version_id,
                    notes,
                    payload,
                    score.total,
                    score.available,
                    1 if score.complete else 0,
                    created_at,
                    now,
                ),
            )
            entry_id = int(cursor.lastrowid)

        conn.execute(
            "DELETE FROM activity_entries WHERE daily_entry_id = ?", (entry_id,)
        )
        for activity_id, activity_value in filtered.items():
            if (
                activity_value.completed is None
                and activity_value.value is None
                and not activity_value.note
                and not activity_value.meta
            ):
                continue
            conn.execute(
                "INSERT INTO activity_entries(daily_entry_id, activity_id, completed, value, "
                "note, meta_json, updated_at) VALUES(?, ?, ?, ?, ?, ?, ?)",
                (
                    entry_id,
                    activity_id,
                    None
                    if activity_value.completed is None
                    else (1 if activity_value.completed else 0),
                    activity_value.value,
                    activity_value.note,
                    json.dumps(activity_value.meta, separators=(",", ":"), ensure_ascii=False),
                    now,
                ),
            )
        return score

    def save_day(
        self,
        value: date,
        values: dict[str, ActivityValue],
        notes: str = "",
        config_version_id: int | None = None,
    ) -> DailyScore:
        with self.db.transaction() as conn:
            return self._save_day_conn(
                conn, value, values, notes, config_version_id=config_version_id
            )

    def delete_entry(self, value: date) -> bool:
        with self.db.transaction() as conn:
            cursor = conn.execute(
                "DELETE FROM daily_entries WHERE entry_date = ?", (value.isoformat(),)
            )
            return cursor.rowcount > 0

    def entries_between(self, start: date, end: date) -> list[DayEntry]:
        rows = self.db.conn.execute(
            "SELECT * FROM daily_entries WHERE entry_date >= ? AND entry_date <= ? "
            "ORDER BY entry_date ASC",
            (start.isoformat(), end.isoformat()),
        ).fetchall()
        return [self._entry_from_row(row) for row in rows]

    def all_entries(self) -> list[DayEntry]:
        rows = self.db.conn.execute(
            "SELECT * FROM daily_entries ORDER BY entry_date ASC"
        ).fetchall()
        return [self._entry_from_row(row) for row in rows]

    def recent_entries(self, limit: int = 30) -> list[DayEntry]:
        rows = self.db.conn.execute(
            "SELECT * FROM daily_entries ORDER BY entry_date DESC LIMIT ?", (limit,)
        ).fetchall()
        return [self._entry_from_row(row) for row in rows]

    def recalculate_all(self, version_id: int | None = None) -> int:
        target_version = version_id or self.active_config_id()
        config = self.config_for_version(target_version)
        if not config:
            raise ValueError("Scoring version does not exist")
        count = 0
        with self.db.transaction() as conn:
            rows = conn.execute(
                "SELECT * FROM daily_entries ORDER BY entry_date ASC"
            ).fetchall()
            for row in rows:
                entry = self._entry_from_row(row)
                values = self._values_for_entry(entry.id, conn)
                score = score_day(entry.entry_date, config, values, entry.notes)
                conn.execute(
                    "UPDATE daily_entries SET config_version_id = ?, score_json = ?, total = ?, "
                    "available = ?, complete = ?, updated_at = ? WHERE id = ?",
                    (
                        target_version,
                        json.dumps(
                            score.to_dict(), separators=(",", ":"), ensure_ascii=False
                        ),
                        score.total,
                        score.available,
                        1 if score.complete else 0,
                        utc_now(),
                        entry.id,
                    ),
                )
                count += 1
        return count

    def obligation_activity(
        self, config: AppConfig | None = None
    ) -> tuple[Section, Activity] | None:
        source = config or self.active_config()
        for section, activity in source.all_activities():
            if activity.method == "obligation":
                return section, activity
        return None

    def list_tasks(self, include_completed: bool = False) -> list[Task]:
        if include_completed:
            rows = self.db.conn.execute(
                "SELECT * FROM tasks ORDER BY status ASC, created_at DESC, id DESC"
            ).fetchall()
        else:
            rows = self.db.conn.execute(
                "SELECT * FROM tasks WHERE status = 'queued' "
                "ORDER BY created_at DESC, id DESC"
            ).fetchall()
        return [self._task_from_row(row) for row in rows]

    def _task_from_row(self, row: sqlite3.Row) -> Task:
        completed_date = row["completed_date"]
        return Task(
            id=int(row["id"]),
            title=str(row["title"]),
            notes=str(row["notes"] or ""),
            status=str(row["status"]),
            created_at=str(row["created_at"]),
            completed_at=str(row["completed_at"]) if row["completed_at"] else None,
            completed_date=date.fromisoformat(str(completed_date))
            if completed_date
            else None,
        )

    def add_task(self, title: str, notes: str = "") -> Task:
        title = title.strip()
        if not title:
            raise ValueError("Task title cannot be empty")
        now = utc_now()
        with self.db.transaction() as conn:
            cursor = conn.execute(
                "INSERT INTO tasks(title, notes, status, created_at) VALUES(?, ?, 'queued', ?)",
                (title, notes, now),
            )
            task_id = int(cursor.lastrowid)
        row = self.db.conn.execute(
            "SELECT * FROM tasks WHERE id = ?", (task_id,)
        ).fetchone()
        if not row:
            raise DatabaseError("Could not create the task")
        return self._task_from_row(row)

    def complete_task(self, task_id: int, value: date) -> DailyScore | None:
        with self.db.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM tasks WHERE id = ?", (task_id,)
            ).fetchone()
            if not row:
                raise ValueError("Task does not exist")
            if str(row["status"]) == "completed":
                entry = self._entry_row(value, conn)
                return self._entry_from_row(entry).score if entry else None
            conn.execute(
                "UPDATE tasks SET status = 'completed', completed_at = ?, completed_date = ? "
                "WHERE id = ?",
                (utc_now(), value.isoformat(), task_id),
            )
            entry = self._entry_row(value, conn)
            if entry:
                version_id = int(entry["config_version_id"])
                config = (
                    self.config_for_version(version_id)
                    or self.config_for_date(value)[1]
                )
            else:
                version_id, config = self.config_for_date(value)
            obligation = self.obligation_activity(config)
            values = (
                self._values_for_entry(int(entry["id"]), conn) if entry else {}
            )
            if obligation:
                _, activity = obligation
                existing = values.get(activity.id) or ActivityValue()
                values[activity.id] = ActivityValue(
                    completed=True,
                    value=existing.value,
                    note=existing.note,
                    meta=existing.meta,
                )
            notes = str(entry["notes"]) if entry else ""
            return self._save_day_conn(
                conn,
                value,
                values,
                notes,
                config_version_id=version_id,
            )

    def delete_task(self, task_id: int, allow_completed: bool = False) -> bool:
        with self.db.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM tasks WHERE id = ?", (task_id,)
            ).fetchone()
            if not row:
                return False
            if str(row["status"]) == "completed" and not allow_completed:
                raise ValueError("Completed tasks cannot be deleted")
            conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
            return True

    def get_preference(self, key: str, default: str = "") -> str:
        return self.db.meta_get(f"ui.{key}") or default

    def set_preference(self, key: str, value: str) -> None:
        self.db.meta_set(f"ui.{key}", value)

    def close(self) -> None:
        self.db.close()

    def __enter__(self) -> Repository:
        return self

    def __exit__(self, *_args: object) -> None:
        self.close()
