from datetime import UTC, date, datetime, time, timedelta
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
