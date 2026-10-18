from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta

from daily_score.core.dates import date_range, month_key, week_start
from daily_score.core.models import AppConfig
from daily_score.core.scoring import (
    STATUS_RECORDED,
    activity_metric_target,
    activity_metric_totals,
)
from daily_score.data.repository import DayEntry, Repository


@dataclass
class ScorePoint:
    day: date
    score: float | None
    complete: bool
    recorded: bool


@dataclass
class MetricPoint:
    day: date
    value: float | None
    target: float
    complete: bool = True


@dataclass
class Summary:
    start: date
    end: date
    days: int
    recorded_days: int
    complete_days: int
    incomplete_days: int
    missing_days: int
    average: float | None
    best_day: DayEntry | None
    worst_day: DayEntry | None
    previous_average: float | None
    delta: float | None


@dataclass
class SectionPerformance:
    section_id: str
    name: str
    color: str
    earned: float
    available: float
    ratio: float
    sample_days: int


@dataclass
class HabitStat:
    activity_id: str
    name: str
    completed: int
    recorded: int

    @property
    def ratio(self) -> float:
        return self.completed / self.recorded if self.recorded else 0.0


@dataclass
class PeriodAverage:
    label: str
    start: date
    average: float
    count: int


@dataclass
class Correlation:
    label: str
    coefficient: float | None
    sample_size: int


class AnalyticsService:
    def __init__(self, repo: Repository) -> None:
        self.repo = repo

    def _entries(self, start: date, end: date) -> list[DayEntry]:
        return self.repo.entries_between(start, end)

    def summary(self, start: date, end: date) -> Summary:
        entries = self._entries(start, end)
        complete = [entry for entry in entries if entry.score.complete]
        incomplete = [entry for entry in entries if not entry.score.complete]
        scores = [entry.score.total for entry in complete]
        average = round(sum(scores) / len(scores), 2) if scores else None
        best = max(complete, key=lambda entry: entry.score.total, default=None)
        worst = min(complete, key=lambda entry: entry.score.total, default=None)
        length = max(0, (end - start).days + 1)
        previous_end = start - timedelta(days=1)
        previous_start = previous_end - timedelta(days=length - 1)
        previous = [
            entry
            for entry in self._entries(previous_start, previous_end)
            if entry.score.complete
        ]
        previous_scores = [entry.score.total for entry in previous]
        previous_average = (
            round(sum(previous_scores) / len(previous_scores), 2)
            if previous_scores
            else None
        )
        delta = (
            round(average - previous_average, 2)
            if average is not None and previous_average is not None
            else None
        )
        return Summary(
            start=start,
            end=end,
            days=length,
            recorded_days=len(entries),
            complete_days=len(complete),
            incomplete_days=len(incomplete),
            missing_days=max(0, length - len(entries)),
            average=average,
            best_day=best,
            worst_day=worst,
            previous_average=previous_average,
            delta=delta,
        )

    def score_series(self, start: date, end: date) -> list[ScorePoint]:
        entries = {entry.entry_date: entry for entry in self._entries(start, end)}
        points: list[ScorePoint] = []
        for day in date_range(start, end):
            entry = entries.get(day)
            if not entry:
                points.append(ScorePoint(day, None, False, False))
            else:
                points.append(
                    ScorePoint(
                        day,
                        entry.score.total,
                        entry.score.complete,
                        True,
                    )
                )
        return points

    def section_performance(
        self, start: date, end: date
    ) -> list[SectionPerformance]:
        entries = [
            entry for entry in self._entries(start, end) if entry.score.complete
        ]
        active_config = self.repo.active_config()
        colors = {
            section.id: section.color for section in active_config.sections
        }
        groups: dict[str, SectionPerformance] = {}
        for entry in entries:
            for section in entry.score.sections:
                if not section.enabled or section.available <= 0:
                    continue
                current = groups.get(section.section_id)
                if not current:
                    current = SectionPerformance(
                        section_id=section.section_id,
                        name=section.name,
                        color=colors.get(section.section_id, "#3584e4"),
                        earned=0.0,
                        available=0.0,
                        ratio=0.0,
                        sample_days=0,
                    )
                    groups[section.section_id] = current
                current.earned += section.earned
                current.available += section.available
                current.sample_days += 1
        results = list(groups.values())
        for item in results:
            item.ratio = item.earned / item.available if item.available else 0.0
        results.sort(key=lambda item: item.ratio, reverse=True)
        return results

    def _config_for_entry(self, entry: DayEntry) -> AppConfig | None:
        return self.repo.config_for_version(entry.config_version_id)

    def metric_series(
        self, start: date, end: date, metric: str
    ) -> list[MetricPoint]:
        entries = {entry.entry_date: entry for entry in self._entries(start, end)}
        points: list[MetricPoint] = []
        for day in date_range(start, end):
            entry = entries.get(day)
            _, day_config = self.repo.config_for_date(day)
            target = activity_metric_target(day_config, metric)
            if not entry:
                points.append(MetricPoint(day, None, target, False))
                continue
            config = self._config_for_entry(entry) or day_config
            values: list[float] = []
            for section, activity in config.all_activities():
                if activity.metric != metric:
                    continue
                section_score = entry.score.section(section.id)
                if not section_score:
                    continue
                item = next(
                    (
                        candidate
                        for candidate in section_score.activities
                        if candidate.activity_id == activity.id
                    ),
                    None,
                )
                if item and item.status == STATUS_RECORDED and item.actual is not None:
                    values.append(float(item.actual))
            points.append(
                MetricPoint(
                    day,
                    sum(values) if values else None,
                    target,
                    entry.score.complete,
                )
            )
        return points

    def habit_completion(self, start: date, end: date) -> list[HabitStat]:
        stats: dict[str, HabitStat] = {}
        for entry in self._entries(start, end):
            for section in entry.score.sections:
                for activity in section.activities:
                    if activity.method != "binary":
                        continue
                    if activity.status != STATUS_RECORDED:
                        continue
                    current = stats.get(activity.activity_id)
                    if not current:
                        current = HabitStat(
                            activity_id=activity.activity_id,
                            name=activity.name,
                            completed=0,
                            recorded=0,
                        )
                        stats[activity.activity_id] = current
                    current.recorded += 1
                    if activity.ratio >= 1.0:
                        current.completed += 1
        results = list(stats.values())
        results.sort(key=lambda item: (item.ratio, item.name), reverse=True)
        return results

    def weekly_averages(self, start: date, end: date) -> list[PeriodAverage]:
        groups: dict[date, list[float]] = defaultdict(list)
        for entry in self._entries(start, end):
            if entry.score.complete:
                groups[week_start(entry.entry_date)].append(entry.score.total)
        return [
            PeriodAverage(
                label=f"Week of {key.isoformat()}",
                start=key,
                average=round(sum(values) / len(values), 2),
                count=len(values),
            )
            for key, values in sorted(groups.items())
        ]

    def monthly_averages(self, start: date, end: date) -> list[PeriodAverage]:
        groups: dict[str, list[float]] = defaultdict(list)
        starts: dict[str, date] = {}
        for entry in self._entries(start, end):
            if entry.score.complete:
                key = month_key(entry.entry_date)
                groups[key].append(entry.score.total)
                starts.setdefault(key, entry.entry_date.replace(day=1))
        return [
            PeriodAverage(
                label=key,
                start=starts[key],
                average=round(sum(values) / len(values), 2),
                count=len(values),
            )
            for key, values in sorted(groups.items())
        ]

    def correlations(self, start: date, end: date) -> list[Correlation]:
        entries = [
            entry for entry in self._entries(start, end) if entry.score.complete
        ]
        metrics = {
            "Sleep duration": "sleep_minutes",
            "Study / work hours": "study_minutes",
            "Exercise repetitions": "exercise_reps",
        }
        results: list[Correlation] = []
        for label, metric in metrics.items():
            score_pairs: list[float] = []
            metric_pairs: list[float] = []
            for entry in entries:
                config = self._config_for_entry(entry)
                if not config:
                    continue
                value = activity_metric_totals(entry.score, config, metric)
                if value is None:
                    continue
                score_pairs.append(entry.score.total)
                metric_pairs.append(value)
            coefficient = _pearson(score_pairs, metric_pairs)
            results.append(
                Correlation(
                    label=label,
                    coefficient=coefficient,
                    sample_size=len(score_pairs),
                )
            )
        return results

    def heatmap_entries(
        self, start: date, end: date
    ) -> dict[date, DayEntry]:
        return {entry.entry_date: entry for entry in self._entries(start, end)}


def _pearson(xs: list[float], ys: list[float]) -> float | None:
    if len(xs) != len(ys) or len(xs) < 3:
        return None
    mean_x = sum(xs) / len(xs)
    mean_y = sum(ys) / len(ys)
    covariance = sum(
        (x - mean_x) * (y - mean_y) for x, y in zip(xs, ys, strict=True)
    )
    variance_x = sum((x - mean_x) ** 2 for x in xs)
    variance_y = sum((y - mean_y) ** 2 for y in ys)
    if variance_x <= 0 or variance_y <= 0:
        return None
    coefficient = covariance / math.sqrt(variance_x * variance_y)
    return max(-1.0, min(1.0, coefficient))
