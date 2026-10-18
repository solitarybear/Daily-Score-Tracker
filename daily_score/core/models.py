from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

METHODS = ("binary", "proportional", "duration", "obligation")
INPUT_KINDS = ("toggle", "reps", "minutes", "sleep", "obligation")
DATE_FORMATS = {
    "YYYY-MM-DD": "%Y-%m-%d",
    "DD/MM/YYYY": "%d/%m/%Y",
    "MM/DD/YYYY": "%m/%d/%Y",
    "DD MMM YYYY": "%d %b %Y",
}
TIME_FORMATS = ("24h", "12h")
UNITS = ("metric", "imperial")


def _number(value: Any, default: float = 0.0) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    if number != number or number in (float("inf"), float("-inf")):
        return default
    return number


def _optional_number(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number or number in (float("inf"), float("-inf")):
        return None
    return number


def _schedule(value: Any) -> list[int]:
    if value is None:
        return [0, 1, 2, 3, 4, 5, 6]
    if not isinstance(value, (list, tuple, set)):
        return [0, 1, 2, 3, 4, 5, 6]
    days: set[int] = set()
    for day in value:
        try:
            parsed = int(day)
        except (TypeError, ValueError):
            continue
        if 0 <= parsed <= 6:
            days.add(parsed)
    return sorted(days) if days else [0, 1, 2, 3, 4, 5, 6]


@dataclass
class Activity:
    id: str
    name: str
    description: str = ""
    method: str = "binary"
    points: float = 0.0
    target: float | None = None
    unit: str = ""
    input_kind: str = "toggle"
    full_credit_min: float | None = None
    full_credit_max: float | None = None
    schedule: list[int] = field(default_factory=lambda: [0, 1, 2, 3, 4, 5, 6])
    enabled: bool = True
    metric: str = ""
    extra: dict[str, Any] = field(default_factory=dict)

    def is_scheduled(self, weekday: int) -> bool:
        return weekday in self.schedule

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "method": self.method,
            "points": self.points,
            "target": self.target,
            "unit": self.unit,
            "input_kind": self.input_kind,
            "full_credit_min": self.full_credit_min,
            "full_credit_max": self.full_credit_max,
            "schedule": list(self.schedule),
            "enabled": self.enabled,
            "metric": self.metric,
            "extra": dict(self.extra),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Activity:
        return cls(
            id=str(data.get("id", "")),
            name=str(data.get("name", "")),
            description=str(data.get("description", "")),
            method=str(data.get("method", "binary")),
            points=_number(data.get("points"), 0.0),
            target=_optional_number(data.get("target")),
            unit=str(data.get("unit", "")),
            input_kind=str(data.get("input_kind", "toggle")),
            full_credit_min=_optional_number(data.get("full_credit_min")),
            full_credit_max=_optional_number(data.get("full_credit_max")),
            schedule=_schedule(data.get("schedule")),
            enabled=bool(data.get("enabled", True)),
            metric=str(data.get("metric", "")),
            extra=dict(data.get("extra") or {}),
        )


@dataclass
class Section:
    id: str
    name: str
    weight: float = 0.0
    color: str = "#3584e4"
    enabled: bool = True
    role: str = ""
    activities: list[Activity] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "weight": self.weight,
            "color": self.color,
            "enabled": self.enabled,
            "role": self.role,
            "activities": [activity.to_dict() for activity in self.activities],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Section:
        activities = data.get("activities")
        return cls(
            id=str(data.get("id", "")),
            name=str(data.get("name", "")),
            weight=_number(data.get("weight"), 0.0),
            color=str(data.get("color", "#3584e4")),
            enabled=bool(data.get("enabled", True)),
            role=str(data.get("role", "")),
            activities=[
                Activity.from_dict(item)
                for item in activities or []
                if isinstance(item, dict)
            ],
        )

    def allocated_points(self) -> float:
        return round(sum(activity.points for activity in self.activities), 4)


@dataclass
class AppConfig:
    sections: list[Section] = field(default_factory=list)
    schema_version: int = 1
    day_boundary: str = "00:00"
    date_format: str = "YYYY-MM-DD"
    time_format: str = "24h"
    units: str = "metric"

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "day_boundary": self.day_boundary,
            "date_format": self.date_format,
            "time_format": self.time_format,
            "units": self.units,
            "sections": [section.to_dict() for section in self.sections],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AppConfig:
        sections = data.get("sections")
        return cls(
            sections=[
                Section.from_dict(item)
                for item in sections or []
                if isinstance(item, dict)
            ],
            schema_version=int(data.get("schema_version", 1) or 1),
            day_boundary=str(data.get("day_boundary", "00:00")),
            date_format=str(data.get("date_format", "YYYY-MM-DD")),
            time_format=str(data.get("time_format", "24h")),
            units=str(data.get("units", "metric")),
        )

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), separators=(",", ":"), ensure_ascii=False)

    @classmethod
    def from_json(cls, payload: str) -> AppConfig:
        data = json.loads(payload)
        if not isinstance(data, dict):
            raise ValueError("Scoring configuration must be a JSON object")
        return cls.from_dict(data)

    def clone(self) -> AppConfig:
        return AppConfig.from_json(self.to_json())

    def find_section(self, section_id: str) -> Section | None:
        return next(
            (section for section in self.sections if section.id == section_id), None
        )

    def find_activity(self, activity_id: str) -> tuple[Section, Activity] | None:
        for section in self.sections:
            for activity in section.activities:
                if activity.id == activity_id:
                    return section, activity
        return None

    def all_activities(self) -> list[tuple[Section, Activity]]:
        return [
            (section, activity)
            for section in self.sections
            for activity in section.activities
        ]

    def total_weight(self) -> float:
        return round(sum(section.weight for section in self.sections), 4)


@dataclass
class ActivityValue:
    completed: bool | None = None
    value: float | None = None
    note: str = ""
    meta: dict[str, Any] = field(default_factory=dict)

    def is_empty(self) -> bool:
        return self.completed is None and self.value is None

    def to_dict(self) -> dict[str, Any]:
        return {
            "completed": self.completed,
            "value": self.value,
            "note": self.note,
            "meta": dict(self.meta),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> ActivityValue:
        if not data:
            return cls()
        completed = data.get("completed")
        return cls(
            completed=bool(completed) if completed is not None else None,
            value=_optional_number(data.get("value")),
            note=str(data.get("note", "")),
            meta=dict(data.get("meta") or {}),
        )
