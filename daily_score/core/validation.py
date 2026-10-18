from __future__ import annotations

import math
import re
from dataclasses import dataclass

from daily_score.core.dates import parse_hhmm
from daily_score.core.models import (
    DATE_FORMATS,
    INPUT_KINDS,
    METHODS,
    TIME_FORMATS,
    UNITS,
    AppConfig,
)

ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_]*$")
WEIGHT_TOLERANCE = 0.01


@dataclass(frozen=True)
class ValidationIssue:
    severity: str
    message: str
    path: str = ""

    @property
    def is_error(self) -> bool:
        return self.severity == "error"


def _finite(value: float | None) -> bool:
    return value is not None and math.isfinite(float(value))


def validate_config(config: AppConfig) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    seen_ids: set[str] = set()
    seen_names: dict[str, str] = {}

    try:
        parse_hhmm(config.day_boundary)
    except ValueError as error:
        issues.append(ValidationIssue("error", str(error), "day_boundary"))

    if config.date_format not in DATE_FORMATS:
        issues.append(
            ValidationIssue("error", "Unknown date format", "date_format")
        )
    if config.time_format not in TIME_FORMATS:
        issues.append(
            ValidationIssue("error", "Unknown time format", "time_format")
        )
    if config.units not in UNITS:
        issues.append(ValidationIssue("error", "Unknown unit system", "units"))

    total_weight = config.total_weight()
    if abs(total_weight - 100.0) > WEIGHT_TOLERANCE:
        issues.append(
            ValidationIssue(
                "error",
                f"Section weights must total 100. Current total is {total_weight:g}.",
                "sections",
            )
        )

    if not config.sections:
        issues.append(
            ValidationIssue("error", "At least one section is required.", "sections")
        )

    for section_index, section in enumerate(config.sections):
        section_path = f"sections[{section_index}]"
        if not section.id:
            issues.append(
                ValidationIssue("error", "Section ID is required.", section_path)
            )
        elif not ID_PATTERN.match(section.id):
            issues.append(
                ValidationIssue(
                    "error",
                    "Section ID may only contain lowercase letters, numbers, and underscores.",
                    f"{section_path}.id",
                )
            )
        elif section.id in seen_ids:
            issues.append(
                ValidationIssue(
                    "error", "Section IDs must be unique.", f"{section_path}.id"
                )
            )
        else:
            seen_ids.add(section.id)

        if not section.name.strip():
            issues.append(
                ValidationIssue("error", "Section name is required.", section_path)
            )
        else:
            normalized = section.name.strip().lower()
            if normalized in seen_names:
                issues.append(
                    ValidationIssue(
                        "warning",
                        f"Section name '{section.name}' is also used elsewhere.",
                        section_path,
                    )
                )
            seen_names[normalized] = section_path

        if not _finite(section.weight) or section.weight < 0:
            issues.append(
                ValidationIssue(
                    "error", "Section weight must be a positive number.", section_path
                )
            )
        if not re.match(r"^#[0-9a-fA-F]{6}$", section.color or ""):
            issues.append(
                ValidationIssue(
                    "error", "Section color must use #RRGGBB.", f"{section_path}.color"
                )
            )

        if not section.activities and section.weight > 0:
            issues.append(
                ValidationIssue(
                    "error",
                    f"Section '{section.name}' has weight but no activities.",
                    section_path,
                )
            )

        allocated = section.allocated_points()
        if abs(allocated - section.weight) > WEIGHT_TOLERANCE:
            issues.append(
                ValidationIssue(
                    "error",
                    f"Activities in '{section.name}' allocate {allocated:g} of {section.weight:g} points.",
                    section_path,
                )
            )

        for activity_index, activity in enumerate(section.activities):
            path = f"{section_path}.activities[{activity_index}]"
            if not activity.id:
                issues.append(
                    ValidationIssue("error", "Activity ID is required.", path)
                )
            elif not ID_PATTERN.match(activity.id):
                issues.append(
                    ValidationIssue(
                        "error",
                        "Activity ID may only contain lowercase letters, numbers, and underscores.",
                        f"{path}.id",
                    )
                )
            elif activity.id in seen_ids:
                issues.append(
                    ValidationIssue(
                        "error", "Activity IDs must be unique.", f"{path}.id"
                    )
                )
            else:
                seen_ids.add(activity.id)

            if not activity.name.strip():
                issues.append(
                    ValidationIssue("error", "Activity name is required.", path)
                )

            if activity.method not in METHODS:
                issues.append(
                    ValidationIssue(
                        "error",
                        f"Unknown scoring method '{activity.method}'.",
                        f"{path}.method",
                    )
                )
            if activity.input_kind not in INPUT_KINDS:
                issues.append(
                    ValidationIssue(
                        "error",
                        f"Unknown input type '{activity.input_kind}'.",
                        f"{path}.input_kind",
                    )
                )

            if not _finite(activity.points) or activity.points < 0:
                issues.append(
                    ValidationIssue(
                        "error", "Activity points cannot be negative.", path
                    )
                )

            if activity.method in ("proportional", "duration", "obligation"):
                if not _finite(activity.target) or float(activity.target or 0) <= 0:
                    issues.append(
                        ValidationIssue(
                            "error",
                            "A target greater than zero is required for this scoring method.",
                            f"{path}.target",
                        )
                    )

            if activity.method == "binary" and activity.input_kind != "toggle":
                issues.append(
                    ValidationIssue(
                        "error",
                        "Binary activities must use the toggle input type.",
                        f"{path}.input_kind",
                    )
                )
            if activity.method == "proportional" and activity.input_kind not in (
                "reps",
                "minutes",
            ):
                issues.append(
                    ValidationIssue(
                        "error",
                        "Percentage scoring requires a repetitions or minutes input.",
                        f"{path}.input_kind",
                    )
                )
            if activity.method == "duration" and activity.input_kind not in (
                "minutes",
                "sleep",
            ):
                issues.append(
                    ValidationIssue(
                        "error",
                        "Duration scoring requires a minutes or sleep input.",
                        f"{path}.input_kind",
                    )
                )
            if activity.method == "obligation" and activity.input_kind != "obligation":
                issues.append(
                    ValidationIssue(
                        "error",
                        "Obligation scoring requires the obligation input type.",
                        f"{path}.input_kind",
                    )
                )

            if activity.full_credit_min is not None:
                if not _finite(activity.full_credit_min) or activity.full_credit_min < 0:
                    issues.append(
                        ValidationIssue(
                            "error",
                            "Full-credit minimum cannot be negative.",
                            f"{path}.full_credit_min",
                        )
                    )
            if activity.full_credit_max is not None:
                if not _finite(activity.full_credit_max) or activity.full_credit_max <= 0:
                    issues.append(
                        ValidationIssue(
                            "error",
                            "Full-credit maximum must be greater than zero.",
                            f"{path}.full_credit_max",
                        )
                    )
            if (
                activity.full_credit_min is not None
                and activity.full_credit_max is not None
                and _finite(activity.full_credit_min)
                and _finite(activity.full_credit_max)
                and activity.full_credit_min > activity.full_credit_max
            ):
                issues.append(
                    ValidationIssue(
                        "error",
                        "Full-credit minimum cannot exceed the maximum.",
                        f"{path}.full_credit_min",
                    )
                )

            for day in activity.schedule:
                if not isinstance(day, int) or not 0 <= day <= 6:
                    issues.append(
                        ValidationIssue(
                            "error",
                            "Schedule days must be between Monday (0) and Sunday (6).",
                            f"{path}.schedule",
                        )
                    )
                    break

    return issues


def config_is_valid(config: AppConfig) -> bool:
    return not any(issue.is_error for issue in validate_config(config))


def error_messages(issues: list[ValidationIssue]) -> list[str]:
    return [issue.message for issue in issues if issue.is_error]


def warning_messages(issues: list[ValidationIssue]) -> list[str]:
    return [issue.message for issue in issues if not issue.is_error]
