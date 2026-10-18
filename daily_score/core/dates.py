from __future__ import annotations

from datetime import date, datetime, time, timedelta

from daily_score.core.models import DATE_FORMATS


def parse_hhmm(value: str) -> time:
    text = (value or "").strip()
    if not text:
        raise ValueError("Time cannot be empty")
    parts = text.split(":")
    if len(parts) != 2:
        raise ValueError("Time must use HH:MM")
    try:
        hour = int(parts[0])
        minute = int(parts[1])
    except ValueError as error:
        raise ValueError("Time must use numbers in HH:MM") from error
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise ValueError("Time must be between 00:00 and 23:59")
    return time(hour, minute)


def time_to_minutes(value: time) -> int:
    return value.hour * 60 + value.minute


def minutes_to_hhmm(value: int) -> str:
    value = max(0, min(int(value), 23 * 60 + 59))
    return f"{value // 60:02d}:{value % 60:02d}"


def logical_date(now: datetime | None = None, boundary: str = "00:00") -> date:
    current = now or datetime.now()
    start = parse_hhmm(boundary)
    if current.time() < start:
        return current.date() - timedelta(days=1)
    return current.date()


def format_display_date(value: date, format_key: str = "YYYY-MM-DD") -> str:
    pattern = DATE_FORMATS.get(format_key, DATE_FORMATS["YYYY-MM-DD"])
    return value.strftime(pattern)


def parse_display_date(value: str, format_key: str = "YYYY-MM-DD") -> date:
    text = (value or "").strip()
    if not text:
        raise ValueError("Date cannot be empty")
    pattern = DATE_FORMATS.get(format_key, DATE_FORMATS["YYYY-MM-DD"])
    try:
        return datetime.strptime(text, pattern).date()
    except ValueError:
        try:
            return datetime.strptime(text, "%Y-%m-%d").date()
        except ValueError as error:
            raise ValueError("Date does not match the selected format") from error


def format_clock(value: time | str, time_format: str = "24h") -> str:
    parsed = parse_hhmm(value) if isinstance(value, str) else value
    if time_format == "12h":
        return parsed.strftime("%I:%M %p").lstrip("0")
    return parsed.strftime("%H:%M")


def sleep_minutes(bedtime: str, wake_time: str) -> int:
    start = time_to_minutes(parse_hhmm(bedtime))
    end = time_to_minutes(parse_hhmm(wake_time))
    if end <= start:
        end += 24 * 60
    return end - start


def format_duration(minutes: float | int | None) -> str:
    if minutes is None:
        return "—"
    total = int(round(float(minutes)))
    if total < 0:
        total = 0
    hours, mins = divmod(total, 60)
    if hours and mins:
        return f"{hours}h {mins}m"
    if hours:
        return f"{hours}h"
    return f"{mins}m"


def format_hours(minutes: float | int | None) -> str:
    if minutes is None:
        return "—"
    return f"{float(minutes) / 60:.2f}h"


def weekday_monday0(value: date) -> int:
    return value.weekday()


def week_start(value: date) -> date:
    return value - timedelta(days=value.weekday())


def month_key(value: date) -> str:
    return value.strftime("%Y-%m")


def date_range(start: date, end: date) -> list[date]:
    if end < start:
        return []
    return [start + timedelta(days=offset) for offset in range((end - start).days + 1)]
