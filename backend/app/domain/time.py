from datetime import UTC, date, datetime, time, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

TimeRange = tuple[datetime, datetime]


def _local_date(value: date | datetime, timezone_name: str) -> date:
    timezone = ZoneInfo(timezone_name)
    if isinstance(value, datetime):
        if value.tzinfo is None:
            raise ValueError("datetime must be timezone-aware")
        return value.astimezone(timezone).date()
    return value


def day_bounds(value: date | datetime, timezone_name: str = "Europe/Kyiv") -> TimeRange:
    local_day = _local_date(value, timezone_name)
    timezone = ZoneInfo(timezone_name)
    next_day = local_day + timedelta(days=1)
    start = datetime.combine(local_day, time.min, tzinfo=timezone)
    end = datetime.combine(next_day, time.min, tzinfo=timezone)
    return start.astimezone(UTC), end.astimezone(UTC)


def month_bounds(value: date | datetime, timezone_name: str = "Europe/Kyiv") -> TimeRange:
    local_day = _local_date(value, timezone_name)
    timezone = ZoneInfo(timezone_name)
    month_start = local_day.replace(day=1)
    if month_start.month == 12:
        next_month = date(month_start.year + 1, 1, 1)
    else:
        next_month = date(month_start.year, month_start.month + 1, 1)
    start = datetime.combine(month_start, time.min, tzinfo=timezone)
    end = datetime.combine(next_month, time.min, tzinfo=timezone)
    return start.astimezone(UTC), end.astimezone(UTC)


Period = Literal["today", "yesterday", "7d", "30d", "month", "all"]
DateRange = tuple[date, date]


def period_dates(period: Period, today: date) -> DateRange | None:
    """Local-date window ``[from, to)`` for a dashboard period; ``None`` means all time."""
    tomorrow = today + timedelta(days=1)
    if period == "today":
        return today, tomorrow
    if period == "yesterday":
        return today - timedelta(days=1), today
    if period == "7d":
        return today - timedelta(days=6), tomorrow
    if period == "30d":
        return today - timedelta(days=29), tomorrow
    if period == "month":
        return today.replace(day=1), tomorrow
    if period == "all":
        return None
    raise ValueError(f"Unsupported period: {period}")


def previous_dates(window: DateRange, *, calendar_month: bool) -> DateRange:
    """Comparison window: the same-length window right before, or for ``month`` the previous
    calendar month truncated to the same number of elapsed days (never past its end)."""
    start, end = window
    length = end - start
    if not calendar_month:
        return start - length, start
    previous_start = (start - timedelta(days=1)).replace(day=1)
    return previous_start, min(previous_start + length, start)
