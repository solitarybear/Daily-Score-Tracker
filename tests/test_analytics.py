from __future__ import annotations

from datetime import date

import pytest

from daily_score.analytics.service import AnalyticsService
from daily_score.core.defaults import default_config
from daily_score.core.models import ActivityValue
from tests.helpers import complete_values, incomplete_values, save_complete


def build_history(repo):
    day1 = date(2026, 1, 5)
    day2 = date(2026, 1, 6)
    day3 = date(2026, 1, 7)
    day4 = date(2026, 1, 8)
    save_complete(repo, day1)
    save_complete(repo, day2, sleep=360)
    save_complete(repo, day3, habits=False)
    repo.save_day(day4, incomplete_values(), "")
    return day1, day2, day3, day4


def test_summary_excludes_missing_and_incomplete_days(repo):
    day1, day2, day3, day4 = build_history(repo)
    service = AnalyticsService(repo)
    summary = service.summary(date(2026, 1, 5), date(2026, 1, 9))
    assert summary.recorded_days == 4
    assert summary.complete_days == 3
    assert summary.incomplete_days == 1
    assert summary.missing_days == 1
    expected = (
        repo.get_entry(day1).score.total
        + repo.get_entry(day2).score.total
        + repo.get_entry(day3).score.total
    ) / 3
    assert summary.average == pytest.approx(round(expected, 2))
    assert summary.best_day.entry_date == day1
    assert summary.worst_day.entry_date == day3
    assert summary.days == 5


def test_score_series_keeps_gaps(repo):
    day1, _day2, _day3, day4 = build_history(repo)
    service = AnalyticsService(repo)
    points = service.score_series(date(2026, 1, 5), date(2026, 1, 9))
    assert len(points) == 5
    assert points[0].score == pytest.approx(100)
    assert points[3].score is not None
    assert points[3].complete is False
    assert points[4].score is None
    assert points[4].recorded is False


def test_section_performance_uses_complete_days_only(repo):
    build_history(repo)
    service = AnalyticsService(repo)
    sections = service.section_performance(date(2026, 1, 5), date(2026, 1, 9))
    discipline = next(item for item in sections if item.section_id == "discipline")
    assert discipline.available == 21
    assert discipline.earned == 14
    assert discipline.sample_days == 3
    assert discipline.ratio == pytest.approx(14 / 21)


def test_metric_series_and_targets(repo):
    build_history(repo)
    service = AnalyticsService(repo)
    study = service.metric_series(date(2026, 1, 5), date(2026, 1, 9), "study_minutes")
    assert study[0].value == 480
    assert study[3].value == 60
    assert study[4].value is None
    assert study[0].target == 480
    sleep = service.metric_series(date(2026, 1, 5), date(2026, 1, 9), "sleep_minutes")
    assert sleep[1].value == 360
    assert sleep[1].target == 480


def test_habit_completion(repo):
    build_history(repo)
    service = AnalyticsService(repo)
    habits = service.habit_completion(date(2026, 1, 5), date(2026, 1, 9))
    bath = next(item for item in habits if item.activity_id == "disc_bath")
    assert bath.recorded == 3
    assert bath.completed == 2
    assert bath.ratio == pytest.approx(2 / 3)
    on_time = next(item for item in habits if item.activity_id == "sleep_on_time")
    assert on_time.recorded == 4
    assert on_time.completed == 4


def test_weekly_and_monthly_averages(repo):
    build_history(repo)
    service = AnalyticsService(repo)
    weekly = service.weekly_averages(date(2026, 1, 5), date(2026, 1, 9))
    assert len(weekly) == 1
    assert weekly[0].count == 3
    monthly = service.monthly_averages(date(2026, 1, 5), date(2026, 1, 9))
    assert len(monthly) == 1
    assert monthly[0].count == 3


def test_correlations_report_sample_size(repo):
    build_history(repo)
    service = AnalyticsService(repo)
    correlations = service.correlations(date(2026, 1, 5), date(2026, 1, 9))
    assert len(correlations) == 3
    for item in correlations:
        assert item.sample_size == 3
    study = next(item for item in correlations if "Study" in item.label)
    assert study.coefficient is None


def test_heatmap_entries_only_include_saved_days(repo):
    build_history(repo)
    service = AnalyticsService(repo)
    entries = service.heatmap_entries(date(2026, 1, 5), date(2026, 1, 9))
    assert set(entries) == {
        date(2026, 1, 5),
        date(2026, 1, 6),
        date(2026, 1, 7),
        date(2026, 1, 8),
    }


def test_default_config_metrics_are_present(repo):
    config = default_config()
    metrics = {activity.metric for _, activity in config.all_activities()}
    assert "study_minutes" in metrics
    assert "sleep_minutes" in metrics
    assert "exercise_reps" in metrics


def test_previous_period_comparison(repo):
    save_complete(repo, date(2026, 2, 1))
    save_complete(repo, date(2026, 2, 2), sleep=360)
    save_complete(repo, date(2026, 2, 4))
    service = AnalyticsService(repo)
    summary = service.summary(date(2026, 2, 2), date(2026, 2, 4))
    assert summary.previous_average == pytest.approx(100.0)
    assert summary.delta == pytest.approx(round(summary.average - 100.0, 2))
