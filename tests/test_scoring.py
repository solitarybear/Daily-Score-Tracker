from __future__ import annotations

from datetime import date

import pytest

from daily_score.core.defaults import default_config
from daily_score.core.models import Activity, ActivityValue, AppConfig, Section
from daily_score.core.scoring import (
    STATUS_MISSING,
    STATUS_NOT_SCHEDULED,
    score_activity,
    score_day,
)
from daily_score.core.validation import validate_config
from tests.helpers import complete_values, incomplete_values

MONDAY = date(2026, 10, 12)


def activity(config: AppConfig, activity_id: str) -> tuple[Section, Activity]:
    found = config.find_activity(activity_id)
    assert found is not None
    return found


def test_default_config_is_valid_and_totals_100():
    config = default_config()
    assert validate_config(config) == []
    assert config.total_weight() == 100
    assert config.find_section("study_work").weight == 60
    assert config.find_section("sleep").weight == 12


def test_binary_scoring():
    config = default_config()
    section, item = activity(config, "disc_bath")
    assert score_activity(section, item, ActivityValue(completed=True), 0).earned == 1
    assert score_activity(section, item, ActivityValue(completed=False), 0).earned == 0
    missing = score_activity(section, item, ActivityValue(), 0)
    assert missing.status == STATUS_MISSING
    assert missing.earned == 0


def test_proportional_scoring_and_cap():
    config = default_config()
    section, item = activity(config, "exercise_pushups")
    assert score_activity(section, item, ActivityValue(value=15), 0).earned == pytest.approx(2)
    assert score_activity(section, item, ActivityValue(value=30), 0).earned == pytest.approx(4)
    assert score_activity(section, item, ActivityValue(value=60), 0).earned == pytest.approx(4)
    assert score_activity(section, item, ActivityValue(value=-5), 0).earned == 0
    assert (
        score_activity(section, item, ActivityValue(value=float("nan")), 0).status
        == STATUS_MISSING
    )


def test_duration_scoring():
    config = default_config()
    section, item = activity(config, "study_ml")
    assert score_activity(section, item, ActivityValue(value=60), 0).earned == pytest.approx(7.5)
    assert score_activity(section, item, ActivityValue(value=120), 0).earned == pytest.approx(15)
    assert score_activity(section, item, ActivityValue(value=240), 0).earned == pytest.approx(15)


def test_duration_acceptable_interval():
    config = default_config()
    section, item = activity(config, "sleep_duration")
    assert score_activity(section, item, ActivityValue(value=450), 0).earned == pytest.approx(8)
    assert score_activity(section, item, ActivityValue(value=420), 0).earned == pytest.approx(8)
    assert score_activity(section, item, ActivityValue(value=540), 0).earned == pytest.approx(8)
    assert score_activity(section, item, ActivityValue(value=360), 0).earned == pytest.approx(
        8 * 360 / 420
    )
    assert score_activity(section, item, ActivityValue(value=600), 0).earned == pytest.approx(
        8 * 540 / 600
    )


def test_obligation_scoring():
    config = default_config()
    section, item = activity(config, "obligation_progress")
    assert score_activity(section, item, ActivityValue(completed=True), 0).earned == 3
    assert score_activity(section, item, ActivityValue(value=30), 0).earned == pytest.approx(1.5)
    recorded_zero = score_activity(section, item, ActivityValue(completed=False), 0)
    assert recorded_zero.status == "recorded"
    assert recorded_zero.earned == 0
    assert score_activity(section, item, ActivityValue(), 0).status == STATUS_MISSING


def test_zero_target_is_safe():
    section = Section(id="s", name="S", weight=5, activities=[])
    item = Activity(
        id="a",
        name="A",
        method="proportional",
        points=5,
        target=0,
        input_kind="reps",
    )
    section.activities.append(item)
    assert score_activity(section, item, ActivityValue(value=5), 0).earned == 5
    assert score_activity(section, item, ActivityValue(value=0), 0).earned == 0


def test_schedule_and_disabled_statuses():
    config = default_config()
    section, item = activity(config, "study_ml")
    item.schedule = [1]
    assert score_activity(section, item, ActivityValue(value=120), 0).status == STATUS_NOT_SCHEDULED
    item.schedule = [0]
    section.enabled = False
    result = score_activity(section, item, ActivityValue(value=120), 0)
    assert result.status == "disabled"
    assert result.available == 0


def test_complete_day_scores_100():
    config = default_config()
    score = score_day(MONDAY, config, complete_values())
    assert score.total == 100
    assert score.earned == 100
    assert score.available == 100
    assert score.complete is True
    assert score.missing_points == 0


def test_incomplete_day_is_provisional_and_not_complete():
    config = default_config()
    score = score_day(MONDAY, config, incomplete_values())
    assert score.complete is False
    assert score.missing_points > 0
    assert 0 < score.total < 100
    assert score.total == pytest.approx(score.earned / score.available * 100)


def test_score_is_bounded_and_missing_day_is_zero():
    config = default_config()
    score = score_day(MONDAY, config, {})
    assert score.total == 0
    assert score.earned == 0
    assert score.available == 100
    assert score.complete is False


def test_disabled_section_reduces_available_points_and_scales():
    config = default_config()
    config.find_section("exercise").enabled = False
    values = complete_values()
    score = score_day(MONDAY, config, values)
    assert score.available == 92
    assert score.total == pytest.approx(100)


def test_off_schedule_activity_reduces_available_points():
    config = default_config()
    _, item = activity(config, "study_project")
    item.schedule = [1]
    score = score_day(MONDAY, config, complete_values())
    assert score.available == 85
    assert score.complete is True
    assert score.total == pytest.approx(100)


def test_missing_required_target_is_validation_error():
    config = default_config()
    _, item = activity(config, "study_ml")
    item.target = None
    messages = [issue.message for issue in validate_config(config) if issue.is_error]
    assert any("target greater than zero" in message.lower() for message in messages)


def test_weight_validation_rejects_102():
    config = default_config()
    config.find_section("study_work").weight = 62
    messages = [issue.message for issue in validate_config(config) if issue.is_error]
    assert any("total 100" in message for message in messages)


def test_activity_allocation_validation():
    config = default_config()
    _, item = activity(config, "study_ml")
    item.points = 10
    messages = [issue.message for issue in validate_config(config) if issue.is_error]
    assert any("allocate" in message for message in messages)

    section = config.find_section("study_work")
    for activity_item in section.activities:
        activity_item.points = 100
    messages = [issue.message for issue in validate_config(config) if issue.is_error]
    assert any("allocate" in message for message in messages)


def test_duplicate_ids_are_rejected():
    config = default_config()
    section = config.sections[0]
    section.activities[1].id = section.activities[0].id
    messages = [issue.message for issue in validate_config(config) if issue.is_error]
    assert any("unique" in message.lower() for message in messages)


def test_reversed_credit_interval_is_rejected():
    config = default_config()
    _, item = activity(config, "sleep_duration")
    item.full_credit_min = 600
    item.full_credit_max = 420
    messages = [issue.message for issue in validate_config(config) if issue.is_error]
    assert any("cannot exceed" in message for message in messages)
