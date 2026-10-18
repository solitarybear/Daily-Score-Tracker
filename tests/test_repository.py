from __future__ import annotations

import csv
import json
from datetime import date

import pytest

from daily_score.core.models import ActivityValue
from daily_score.data.backup import (
    backup_database,
    export_csv,
    export_json,
    restore_database,
    validate_database_file,
)
from tests.helpers import complete_values, incomplete_values, save_complete


def test_seed_config_and_persistence(repo, tmp_path):
    assert repo.active_config().total_weight() == 100
    assert len(repo.config_history()) == 1
    assert repo.db_path.exists()

    day = date(2026, 1, 5)
    score = repo.save_day(day, complete_values(), "notes")
    assert score.total == 100
    entry = repo.get_entry(day)
    assert entry is not None
    assert entry.score.total == 100
    assert entry.notes == "notes"
    assert repo.values_for_date(day)["study_ml"].value == 120

    repo.close()
    reopened = type(repo)(tmp_path / "test.db")
    try:
        entry = reopened.get_entry(day)
        assert entry is not None
        assert entry.score.total == 100
        assert reopened.values_for_date(day)["study_dsa"].value == 240
    finally:
        reopened.close()


def test_editing_previous_day_updates_score(repo):
    day = date(2026, 2, 1)
    save_complete(repo, day)
    values = repo.values_for_date(day)
    values["exercise_pushups"] = ActivityValue(value=15)
    score = repo.save_day(day, values, "edited")
    assert score.total == pytest.approx(98.0)
    assert repo.get_entry(day).score.total == pytest.approx(98.0)
    assert repo.get_entry(day).notes == "edited"


def test_incomplete_day_is_stored_without_becoming_complete(repo):
    day = date(2026, 2, 2)
    score = repo.save_day(day, incomplete_values(), "")
    assert score.complete is False
    assert score.total > 0
    entry = repo.get_entry(day)
    assert entry is not None
    assert entry.score.complete is False
    assert entry.score.missing_points > 0


def test_config_versioning_keeps_existing_entry(repo):
    old_day = date(2025, 12, 31)
    save_complete(repo, old_day)
    old_entry = repo.get_entry(old_day)
    old_version = old_entry.config_version_id

    config = repo.active_config().clone()
    study = config.find_section("study_work")
    study.activities[0].points = 20
    study.activities[1].points = 25
    study.activities[2].points = 15
    new_version = repo.publish_config(
        config, "Study allocation", effective_from=date(2026, 1, 1)
    )
    assert new_version != old_version

    assert repo.get_entry(old_day).config_version_id == old_version
    assert repo.config_for_date(date(2025, 12, 15))[0] == old_version
    assert repo.config_for_date(date(2026, 1, 2))[0] == new_version

    new_day = date(2026, 1, 2)
    save_complete(repo, new_day)
    assert repo.get_entry(new_day).config_version_id == new_version
    assert repo.get_entry(old_day).config_version_id == old_version


def test_recalculate_history_applies_active_version(repo):
    old_day = date(2025, 12, 31)
    save_complete(repo, old_day)
    old_version = repo.get_entry(old_day).config_version_id
    config = repo.active_config().clone()
    config.find_section("sleep").activities[0].points = 6
    config.find_section("sleep").activities[1].points = 6
    new_version = repo.publish_config(
        config, "Sleep allocation", effective_from=date(2026, 1, 1)
    )
    count = repo.recalculate_all(new_version)
    assert count == 1
    entry = repo.get_entry(old_day)
    assert entry.config_version_id == new_version
    assert entry.config_version_id != old_version


def test_history_edit_uses_original_version(repo):
    old_day = date(2025, 12, 31)
    save_complete(repo, old_day)
    old_version = repo.get_entry(old_day).config_version_id
    config = repo.active_config().clone()
    study = config.find_section("study_work")
    study.activities[0].points = 20
    study.activities[1].points = 25
    study.activities[2].points = 15
    repo.publish_config(config, "new", effective_from=date(2026, 1, 1))

    values = repo.values_for_date(old_day)
    values["study_ml"] = ActivityValue(value=60)
    repo.save_day(old_day, values, "historical edit")
    entry = repo.get_entry(old_day)
    assert entry.config_version_id == old_version
    assert entry.score.total == pytest.approx(92.5)


def test_task_completion_awards_obligation_once(repo):
    day = date(2026, 3, 1)
    repo.save_day(day, {}, "")
    baseline = repo.get_entry(day).score.total
    first = repo.add_task("Submit form")
    after_first = repo.complete_task(first.id, day)
    assert after_first.total == pytest.approx(baseline + 3)
    second = repo.add_task("Second task")
    after_second = repo.complete_task(second.id, day)
    assert after_second.total == pytest.approx(after_first.total)
    assert len(repo.list_tasks(include_completed=True)) == 2
    assert len(repo.list_tasks()) == 0
    with pytest.raises(ValueError):
        repo.delete_task(first.id)


def test_queued_task_can_be_deleted(repo):
    task = repo.add_task("Temporary")
    assert repo.delete_task(task.id) is True
    assert repo.list_tasks() == []


def test_task_validation(repo):
    with pytest.raises(ValueError):
        repo.add_task("   ")
    with pytest.raises(ValueError):
        repo.complete_task(999, date(2026, 1, 1))


def test_preferences(repo):
    assert repo.get_preference("theme", "system") == "system"
    repo.set_preference("theme", "dark")
    assert repo.get_preference("theme") == "dark"


def test_backup_restore_roundtrip(repo, tmp_path):
    day_one = date(2026, 4, 1)
    day_two = date(2026, 4, 2)
    save_complete(repo, day_one)
    backup_path = tmp_path / "backup.db"
    backup_database(repo, backup_path)
    assert backup_path.exists()
    valid, message = validate_database_file(backup_path)
    assert valid, message

    save_complete(repo, day_two)
    assert repo.get_entry(day_two) is not None
    safety = restore_database(repo, backup_path)
    assert safety.exists()
    assert repo.get_entry(day_one) is not None
    assert repo.get_entry(day_two) is None
    assert repo.active_config().total_weight() == 100


def test_invalid_restore_is_rejected(repo, tmp_path):
    invalid = tmp_path / "not-a-db.txt"
    invalid.write_text("hello", encoding="utf-8")
    valid, message = validate_database_file(invalid)
    assert not valid
    assert "not" in message.lower()
    with pytest.raises(ValueError):
        restore_database(repo, invalid)


def test_json_and_csv_export(repo, tmp_path):
    day = date(2026, 5, 1)
    save_complete(repo, day)
    json_path = tmp_path / "export.json"
    csv_path = tmp_path / "export.csv"
    export_json(repo, json_path)
    export_csv(repo, csv_path)

    payload = json.loads(json_path.read_text(encoding="utf-8"))
    assert payload["app_id"] == "daily-score-tracker"
    assert payload["daily_entries"][0]["entry_date"] == "2026-05-01"
    assert payload["daily_entries"][0]["score"]["total"] == 100
    assert payload["config_versions"]

    with csv_path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert rows[0]["date"] == "2026-05-01"
    assert rows[0]["score"] == "100.00"
    assert rows[0]["complete"] == "yes"


def test_delete_entry(repo):
    day = date(2026, 6, 1)
    save_complete(repo, day)
    assert repo.delete_entry(day) is True
    assert repo.get_entry(day) is None
    assert repo.delete_entry(day) is False
