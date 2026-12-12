from datetime import date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from app.deps import CurrentUser
from app.domain.money import quantize
from app.domain.stats import (
    EMPTY_DIRECTION,
    PeriodStats,
    compute_stats_from_totals,
)
from app.domain.time import DateRange, Period, day_bounds, period_dates, previous_dates
from app.errors import BadRequestError
from app.modules.settings.repo import get_or_create_settings
from app.modules.stats import repo
from app.modules.stats.schemas import StatsBlock, StatsResponse, StatsSeriesResponse

ZERO = Decimal("0")
UAH = Decimal("0.01")
FINE = Decimal("0.000001")
MAX_SERIES_DAYS = 400


def _local_date(timezone_name: str) -> date:
    return datetime.now(ZoneInfo(timezone_name)).date()


async def compute_period(
    session: AsyncSession,
    user: CurrentUser,
    window: DateRange | None,
    usdt_rate: Decimal,
) -> PeriodStats:
    """Unrounded stats for a local-date window (``None`` = all time)."""
    start = end = None
    date_from = date_to = None
    if window is not None:
        date_from, date_to = window
        start = day_bounds(date_from, user.timezone)[0]
        end = day_bounds(date_to, user.timezone)[0]
    totals = await repo.direction_totals(session, user.id, start, end)
    expenses = await repo.expense_totals(session, user.id, date_from, date_to)
    return compute_stats_from_totals(
        totals.get((None, "sell"), EMPTY_DIRECTION),
        totals.get((None, "buy"), EMPTY_DIRECTION),
        sum(expenses.values(), ZERO),
        usdt_rate,
    )


def _block(stats: PeriodStats, window: DateRange | None) -> StatsBlock:
    def fine(value: Decimal) -> Decimal:
        return quantize(value, FINE)

    def uah(value: Decimal) -> Decimal:
        return quantize(value, UAH)

    return StatsBlock(
        date_from=window[0] if window else None,
        date_to=window[1] if window else None,
        count=stats.sell.count + stats.buy.count,
        sell_count=stats.sell.count,
        buy_count=stats.buy.count,
        sell_qty=fine(stats.sell.qty_usdt),
        buy_qty=fine(stats.buy.qty_usdt),
        sell_uah=uah(stats.sell.uah),
        buy_uah=uah(stats.buy.uah),
        avg_sell=fine(stats.avg_sell),
        avg_buy=fine(stats.avg_buy),
        spread=fine(stats.spread),
        spread_pct=fine(stats.spread_pct),
        matched=fine(stats.matched_usdt),
        unclosed=fine(stats.unclosed_usdt),
        conversion_rate=fine(stats.conversion_rate),
        gross=fine(stats.gross_usdt),
        exch_fees=fine(stats.exchange_fees_usdt),
        bank_fees_usdt=fine(stats.bank_fees_usdt),
        warm_uah=uah(stats.warm_uah),
        warm_usdt=fine(stats.warm_usdt),
        net=fine(stats.net_usdt) if stats.net_usdt is not None else None,
        net_uah=uah(stats.net_uah) if stats.net_uah is not None else None,
        turnover_uah=uah(stats.turnover_uah),
        turnover_usdt=fine(stats.turnover_usdt),
        total_fees_uah=uah(stats.total_fees_uah),
    )


def _resolve_window(
    user: CurrentUser,
    period: Period | None,
    date_from: date | None,
    date_to: date | None,
) -> tuple[DateRange | None, bool]:
    if date_from is not None or date_to is not None:
        if period is not None:
            raise BadRequestError("invalid_period", "Use either period or from/to, not both")
        if date_from is None or date_to is None or date_from >= date_to:
            raise BadRequestError("invalid_period", "from and to are required and from < to")
        return (date_from, date_to), False
    chosen: Period = period or "today"
    return period_dates(chosen, _local_date(user.timezone)), chosen == "month"


async def get_stats(
    session: AsyncSession,
    user: CurrentUser,
    *,
    period: Period | None,
    date_from: date | None,
    date_to: date | None,
    compare: bool,
) -> StatsResponse:
    window, calendar_month = _resolve_window(user, period, date_from, date_to)
    settings = await get_or_create_settings(session, user.id)
    current = await compute_period(session, user, window, settings.usdt_rate)
    previous_block: StatsBlock | None = None
    if compare and window is not None:
        previous_window = previous_dates(window, calendar_month=calendar_month)
        previous = await compute_period(session, user, previous_window, settings.usdt_rate)
        previous_block = _block(previous, previous_window)
    return StatsResponse(current=_block(current, window), previous=previous_block)


async def get_series(
    session: AsyncSession,
    user: CurrentUser,
    date_from: date,
    date_to: date,
) -> StatsSeriesResponse:
    """Per-local-day stats (one SQL aggregate), used by the dashboard chart and day list."""
    if date_from >= date_to:
        raise BadRequestError("invalid_period", "from must be earlier than to")
    if (date_to - date_from).days > MAX_SERIES_DAYS:
        raise BadRequestError("period_too_long", "Series window must not exceed 400 days")
    settings = await get_or_create_settings(session, user.id)
    start = day_bounds(date_from, user.timezone)[0]
    end = day_bounds(date_to, user.timezone)[0]
    totals = await repo.direction_totals(session, user.id, start, end, timezone_name=user.timezone)
    expenses = await repo.expense_totals(session, user.id, date_from, date_to)
    items: list[StatsBlock] = []
    day = date_from
    while day < date_to:
        sell = totals.get((day, "sell"), EMPTY_DIRECTION)
        buy = totals.get((day, "buy"), EMPTY_DIRECTION)
        stats = compute_stats_from_totals(sell, buy, expenses.get(day, ZERO), settings.usdt_rate)
        items.append(_block(stats, (day, day + timedelta(days=1))))
        day += timedelta(days=1)
    return StatsSeriesResponse(items=items)
