from __future__ import annotations

from daily_score.core.models import Activity, AppConfig, Section


def _binary(
    activity_id: str,
    name: str,
    points: float,
    description: str = "",
    metric: str = "",
) -> Activity:
    return Activity(
        id=activity_id,
        name=name,
        description=description,
        method="binary",
        points=points,
        input_kind="toggle",
        metric=metric,
    )


def default_config() -> AppConfig:
    study = Section(
        id="study_work",
        name="Study & Work",
        weight=60,
        color="#3584e4",
        role="study",
        activities=[
            Activity(
                id="study_ml",
                name="Machine Learning",
                description="Focused machine learning study",
                method="duration",
                points=15,
                target=120,
                unit="minutes",
                input_kind="minutes",
                metric="study_minutes",
            ),
            Activity(
                id="study_dsa",
                name="DSA",
                description="Data structures and algorithms practice",
                method="duration",
                points=30,
                target=240,
                unit="minutes",
                input_kind="minutes",
                metric="study_minutes",
            ),
            Activity(
                id="study_project",
                name="Project / work",
                description="Project development or focused work",
                method="duration",
                points=15,
                target=120,
                unit="minutes",
                input_kind="minutes",
                metric="study_minutes",
            ),
        ],
    )
    sleep = Section(
        id="sleep",
        name="Sleep",
        weight=12,
        color="#9141ac",
        role="sleep",
        activities=[
            Activity(
                id="sleep_duration",
                name="Sleep duration",
                description="Actual sleep, with full credit inside the acceptable interval",
                method="duration",
                points=8,
                target=480,
                unit="minutes",
                input_kind="sleep",
                full_credit_min=420,
                full_credit_max=540,
                metric="sleep_minutes",
            ),
            _binary(
                "sleep_on_time",
                "Slept at planned time",
                4,
                "Distinct from total sleep duration",
            ),
        ],
    )
    exercise = Section(
        id="exercise",
        name="Exercise",
        weight=8,
        color="#e66100",
        role="exercise",
        activities=[
            Activity(
                id="exercise_pushups",
                name="Push-ups",
                method="proportional",
                points=4,
                target=30,
                unit="reps",
                input_kind="reps",
                metric="exercise_reps",
            ),
            Activity(
                id="exercise_squats",
                name="Squats",
                method="proportional",
                points=4,
                target=30,
                unit="reps",
                input_kind="reps",
                metric="exercise_reps",
            ),
        ],
    )
    discipline = Section(
        id="discipline",
        name="Discipline",
        weight=7,
        color="#26a269",
        role="discipline",
        activities=[
            _binary("disc_bath", "Bath", 1),
            _binary("disc_brush", "Brush teeth", 1),
            _binary("disc_mandir", "Mandir / prayer", 1),
            _binary("disc_clothes", "Clothes washing", 1),
            _binary("disc_dry_fruits", "Soaking dry fruits", 1),
            _binary("disc_skincare", "Night skincare", 1),
            _binary(
                "disc_expense",
                "Expense recording",
                1,
                "Daily expenditure written down",
            ),
        ],
    )
    diet = Section(
        id="diet",
        name="Diet",
        weight=5,
        color="#e5a50a",
        role="diet",
        activities=[
            _binary("diet_breakfast", "Breakfast", 1),
            _binary("diet_lunch", "Lunch", 1),
            _binary("diet_snack", "Evening snack", 1),
            _binary("diet_dinner", "Dinner", 1),
            _binary("diet_milk", "Night milk", 1),
        ],
    )
    family = Section(
        id="family",
        name="Family Calls",
        weight=5,
        color="#c061cb",
        role="family",
        activities=[
            _binary(
                "family_call",
                "Planned family call",
                5,
                "Record whether the planned call happened",
            )
        ],
    )
    obligations = Section(
        id="obligations",
        name="Obligations",
        weight=3,
        color="#5e5c64",
        role="obligations",
        activities=[
            Activity(
                id="obligation_progress",
                name="Obligation progress",
                description="Complete a queued task or record at least one hour of obligation work",
                method="obligation",
                points=3,
                target=60,
                unit="minutes",
                input_kind="obligation",
            )
        ],
    )
    return AppConfig(
        sections=[
            study,
            sleep,
            exercise,
            discipline,
            diet,
            family,
            obligations,
        ]
    )
