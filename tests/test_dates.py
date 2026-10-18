from __future__ import annotations

from datetime import date, datetime

import pytest

from daily_score.core.dates import (
    date_range,
    format_display_date,
    format_duration,
    logical_date,
    minutes_to_hhmm,
    parse_display_date,
    parse_hhmm,
    sleep_minutes,
)


def test_logical_date_boundary():
    early = datetime(2026, 10, 18, 2, 30)
    late = datetime(2026, 10, 18, 4, 30)
    assert logical_date(early, "04:00") == date(2026, 10, 17)
    assert logical_date(late, "04:00") == date(2026, 10, 18)
    assert logical_date(early, "00:00") == date(2026, 10, 18)


def test_time_parsing_and_validation():
    assert parse_hhmm("04:05").hour == 4
    assert parse_hhmm("4:05").minute == 5
    assert minutes_to_hhmm(245) == "04:05"
    with pytest.raises(ValueError):
        parse_hhmm("24:00")
    with pytest.raises(ValueError):
        parse_hhmm("noon")


def test_sleep_duration_crosses_midnight():
    assert sleep_minutes("23:30", "07:00") == 450
    assert sleep_minutes("01:00", "03:00") == 120
    assert sleep_minutes("23:00", "23:00") == 24 * 60


def test_display_date_formats():
    day = date(2026, 10, 18)
    assert format_display_date(day, "YYYY-MM-DD") == "2026-10-18"
    assert format_display_date(day, "DD/MM/YYYY") == "18/10/2026"
    assert format_display_date(day, "MM/DD/YYYY") == "10/18/2026"
    assert parse_display_date("18/10/2026", "DD/MM/YYYY") == day
    assert parse_display_date("2026-10-18", "DD/MM/YYYY") == day


def test_duration_formatting():
    assert format_duration(450) == "7h 30m"
    assert format_duration(120) == "2h"
    assert format_duration(0) == "0m"
    assert format_duration(None) == "—"


def test_date_range():
    assert len(date_range(date(2026, 1, 1), date(2026, 1, 3))) == 3
    assert date_range(date(2026, 1, 3), date(2026, 1, 1)) == []
