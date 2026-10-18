from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from daily_score.core.models import Activity, ActivityValue, AppConfig, Section

STATUS_MISSING = "missing"
STATUS_RECORDED = "recorded"
STATUS_DISABLED = "disabled"
STATUS_NOT_SCHEDULED = "not_scheduled"


def _finite(value: float | None) -> bool:
    return value is not None and math.isfinite(float(value))


def _clamp_ratio(value: float) -> float:
    if not math.isfinite(value):
        return 0.0
    return max(0.0, min(1.0, value))


@dataclass
class ActivityScore:
    activity_id: str
    section_id: str
    name: str
    method: str
    available: float
    earned: float
    status: str
    actual: float | None
    target: float | None
    ratio: float
    note: str = ""
    unit: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "activity_id": self.activity_id,
            "section_id": self.section_id,
            "name": self.name,
            "method": self.method,
            "available": round(self.available, 4),
            "earned": round(self.earned, 4),
            "status": self.status,
            "actual": self.actual,
            "target": self.target,
            "ratio": round(self.ratio, 4),
            "note": self.note,
            "unit": self.unit,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ActivityScore:
        return cls(
            activity_id=str(data.get("activity_id", "")),
            section_id=str(data.get("section_id", "")),
            name=str(data.get("name", "")),
            method=str(data.get("method", "")),
            available=float(data.get("available", 0) or 0),
            earned=float(data.get("earned", 0) or 0),
            status=str(data.get("status", STATUS_MISSING)),
            actual=data.get("actual"),
            target=data.get("target"),
            ratio=float(data.get("ratio", 0) or 0),
            note=str(data.get("note", "")),
            unit=str(data.get("unit", "")),
        )


@dataclass
class SectionScore:
    section_id: str
    name: str
    role: str
    weight: float
    available: float
    earned: float
    activities: list[ActivityScore] = field(default_factory=list)
    enabled: bool = True

    @property
    def ratio(self) -> float:
        if self.available <= 0:
            return 0.0
        return _clamp_ratio(self.earned / self.available)

    def to_dict(self) -> dict[str, Any]:
        return {
            "section_id": self.section_id,
            "name": self.name,
            "role": self.role,
            "weight": round(self.weight, 4),
            "available": round(self.available, 4),
            "earned": round(self.earned, 4),
            "ratio": round(self.ratio, 4),
            "enabled": self.enabled,
            "activities": [activity.to_dict() for activity in self.activities],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SectionScore:
        return cls(
            section_id=str(data.get("section_id", "")),
            name=str(data.get("name", "")),
            role=str(data.get("role", "")),
            weight=float(data.get("weight", 0) or 0),
            available=float(data.get("available", 0) or 0),
            earned=float(data.get("earned", 0) or 0),
            activities=[
                ActivityScore.from_dict(item)
                for item in data.get("activities") or []
                if isinstance(item, dict)
            ],
            enabled=bool(data.get("enabled", True)),
        )


@dataclass
class DailyScore:
    entry_date: str
    earned: float
    available: float
    total: float
    complete: bool
    missing_points: float
    sections: list[SectionScore] = field(default_factory=list)
    notes: str = ""

    @property
    def complete_label(self) -> str:
        return "Complete" if self.complete else "Incomplete"

    def to_dict(self) -> dict[str, Any]:
        return {
            "entry_date": self.entry_date,
            "earned": round(self.earned, 4),
            "available": round(self.available, 4),
            "total": round(self.total, 2),
            "complete": self.complete,
            "missing_points": round(self.missing_points, 4),
            "notes": self.notes,
            "sections": [section.to_dict() for section in self.sections],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> DailyScore:
        return cls(
            entry_date=str(data.get("entry_date", "")),
            earned=float(data.get("earned", 0) or 0),
            available=float(data.get("available", 0) or 0),
            total=float(data.get("total", 0) or 0),
            complete=bool(data.get("complete", False)),
            missing_points=float(data.get("missing_points", 0) or 0),
            sections=[
                SectionScore.from_dict(item)
                for item in data.get("sections") or []
                if isinstance(item, dict)
            ],
            notes=str(data.get("notes", "")),
        )

    def section(self, section_id: str) -> SectionScore | None:
        return next(
            (
                section
                for section in self.sections
                if section.section_id == section_id
            ),
            None,
        )


def score_activity(
    section: Section,
    activity: Activity,
    value: ActivityValue | None,
    weekday: int,
) -> ActivityScore:
    value = value or ActivityValue()
    if not section.enabled or not activity.enabled:
        return ActivityScore(
            activity_id=activity.id,
            section_id=section.id,
            name=activity.name,
            method=activity.method,
            available=0.0,
            earned=0.0,
            status=STATUS_DISABLED,
            actual=value.value,
            target=activity.target,
            ratio=0.0,
            note=value.note,
            unit=activity.unit,
        )
    if not activity.is_scheduled(weekday):
        return ActivityScore(
            activity_id=activity.id,
            section_id=section.id,
            name=activity.name,
            method=activity.method,
            available=0.0,
            earned=0.0,
            status=STATUS_NOT_SCHEDULED,
            actual=value.value,
            target=activity.target,
            ratio=0.0,
            note=value.note,
            unit=activity.unit,
        )

    available = max(0.0, float(activity.points))
    status = STATUS_RECORDED
    ratio = 0.0

    if activity.method == "binary":
        if value.completed is None:
            status = STATUS_MISSING
        else:
            ratio = 1.0 if value.completed else 0.0
    elif activity.method == "proportional":
        if not _finite(value.value):
            status = STATUS_MISSING
        else:
            actual = max(0.0, float(value.value or 0))
            target = float(activity.target or 0)
            ratio = _clamp_ratio(actual / target) if target > 0 else (1.0 if actual > 0 else 0.0)
    elif activity.method == "duration":
        if not _finite(value.value):
            status = STATUS_MISSING
        else:
            ratio = _duration_ratio(activity, max(0.0, float(value.value or 0)))
    elif activity.method == "obligation":
        if value.completed is True:
            ratio = 1.0
        elif not _finite(value.value) and value.completed is None:
            status = STATUS_MISSING
        elif not _finite(value.value):
            ratio = 0.0
        else:
            actual = max(0.0, float(value.value or 0))
            target = float(activity.target or 0)
            ratio = _clamp_ratio(actual / target) if target > 0 else (1.0 if actual > 0 else 0.0)
    else:
        status = STATUS_MISSING

    earned = available * ratio if status == STATUS_RECORDED else 0.0
    return ActivityScore(
        activity_id=activity.id,
        section_id=section.id,
        name=activity.name,
        method=activity.method,
        available=available,
        earned=earned,
        status=status,
        actual=value.value,
        target=activity.target,
        ratio=ratio,
        note=value.note,
        unit=activity.unit,
    )


def _duration_ratio(activity: Activity, actual: float) -> float:
    target = float(activity.target or 0)
    minimum = activity.full_credit_min
    maximum = activity.full_credit_max
    if minimum is not None and minimum > 0 and actual < minimum:
        return _clamp_ratio(actual / minimum)
    if maximum is not None and maximum > 0 and actual > maximum:
        return _clamp_ratio(maximum / actual)
    if target <= 0:
        return 1.0 if actual > 0 else 0.0
    if minimum is None and maximum is None:
        return _clamp_ratio(actual / target)
    return 1.0


def score_day(
    entry_date: date,
    config: AppConfig,
    values: dict[str, ActivityValue] | None = None,
    notes: str = "",
) -> DailyScore:
    values = values or {}
    weekday = entry_date.weekday()
    section_scores: list[SectionScore] = []
    total_available = 0.0
    total_earned = 0.0
    missing = 0.0

    for section in config.sections:
        activity_scores: list[ActivityScore] = []
        section_available = 0.0
        section_earned = 0.0
        for activity in section.activities:
            result = score_activity(
                section, activity, values.get(activity.id), weekday
            )
            activity_scores.append(result)
            section_available += result.available
            section_earned += result.earned
            if result.status == STATUS_MISSING:
                missing += result.available
        total_available += section_available
        total_earned += section_earned
        section_scores.append(
            SectionScore(
                section_id=section.id,
                name=section.name,
                role=section.role,
                weight=section.weight,
                available=section_available,
                earned=section_earned,
                activities=activity_scores,
                enabled=section.enabled,
            )
        )

    if total_available > 0:
        total = max(0.0, min(100.0, total_earned / total_available * 100.0))
    else:
        total = 0.0
    complete = total_available > 0 and missing <= 0.0001

    return DailyScore(
        entry_date=entry_date.isoformat(),
        earned=round(total_earned, 4),
        available=round(total_available, 4),
        total=round(total, 2),
        complete=complete,
        missing_points=round(missing, 4),
        sections=section_scores,
        notes=notes,
    )


def activity_metric_totals(
    score: DailyScore, config: AppConfig, metric: str
) -> float | None:
    total = 0.0
    found = False
    for section, activity in config.all_activities():
        if activity.metric != metric:
            continue
        section_score = score.section(section.id)
        if not section_score:
            continue
        activity_score = next(
            (
                item
                for item in section_score.activities
                if item.activity_id == activity.id
            ),
            None,
        )
        if activity_score is None or activity_score.status != STATUS_RECORDED:
            continue
        if activity_score.actual is None:
            continue
        total += float(activity_score.actual)
        found = True
    return total if found else None


def activity_metric_target(config: AppConfig, metric: str) -> float:
    return sum(
        float(activity.target or 0)
        for _, activity in config.all_activities()
        if activity.metric == metric and activity.enabled
    )


def study_summary(
    score: DailyScore, config: AppConfig
) -> tuple[float | None, float]:
    actual = activity_metric_totals(score, config, "study_minutes")
    target = activity_metric_target(config, "study_minutes")
    return actual, target


def sleep_summary(
    score: DailyScore, config: AppConfig
) -> tuple[float | None, float]:
    actual = activity_metric_totals(score, config, "sleep_minutes")
    target = activity_metric_target(config, "sleep_minutes")
    return actual, target


def exercise_summary(
    score: DailyScore, config: AppConfig
) -> tuple[float | None, float]:
    actual = activity_metric_totals(score, config, "exercise_reps")
    target = activity_metric_target(config, "exercise_reps")
    return actual, target
