from __future__ import annotations

from datetime import date

from daily_score.core.models import ActivityValue
from daily_score.data.repository import Repository


def complete_values(
    study_ml: float = 120,
    study_dsa: float = 240,
    study_project: float = 120,
    sleep: float = 450,
    sleep_on_time: bool = True,
    pushups: float = 30,
    squats: float = 30,
    habits: bool = True,
    duty: bool = True,
    family: bool = True,
    obligation: bool = True,
) -> dict[str, ActivityValue]:
    values = {
        "study_ml": ActivityValue(value=study_ml),
        "study_dsa": ActivityValue(value=study_dsa),
        "study_project": ActivityValue(value=study_project),
        "sleep_duration": ActivityValue(value=sleep),
        "sleep_on_time": ActivityValue(completed=sleep_on_time),
        "exercise_pushups": ActivityValue(value=pushups),
        "exercise_squats": ActivityValue(value=squats),
        "disc_bath": ActivityValue(completed=habits),
        "disc_brush": ActivityValue(completed=habits),
        "disc_mandir": ActivityValue(completed=habits),
        "disc_clothes": ActivityValue(completed=habits),
        "disc_dry_fruits": ActivityValue(completed=habits),
        "disc_skincare": ActivityValue(completed=habits),
        "disc_expense": ActivityValue(completed=habits),
        "diet_breakfast": ActivityValue(completed=duty),
        "diet_lunch": ActivityValue(completed=duty),
        "diet_snack": ActivityValue(completed=duty),
        "diet_dinner": ActivityValue(completed=duty),
        "diet_milk": ActivityValue(completed=duty),
        "family_call": ActivityValue(completed=family),
        "obligation_progress": ActivityValue(completed=obligation),
    }
    return values


def save_complete(repo: Repository, day: date, **overrides):
    return repo.save_day(day, complete_values(**overrides), "complete test day")


def incomplete_values() -> dict[str, ActivityValue]:
    return {
        "study_ml": ActivityValue(value=60),
        "sleep_on_time": ActivityValue(completed=True),
    }
