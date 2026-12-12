"""T2.9 — period windows and aggregated-stats formulas (pure domain)."""

from datetime import date
from decimal import Decimal

import pytest

from app.domain.money import quantize
from app.domain.stats import (
    EMPTY_DIRECTION,
    DealStat,
    DirectionStats,
    compute_stats,
    compute_stats_from_totals,
)
from app.domain.time import period_dates, previous_dates

TODAY = date(2025, 3, 31)
SIX = Decimal("0.000001")


@pytest.mark.parametrize(
    ("period", "expected"),
    [
        ("today", (date(2025, 3, 31), date(2025, 4, 1))),
        ("yesterday", (date(2025, 3, 30), date(2025, 3, 31))),
        ("7d", (date(2025, 3, 25), date(2025, 4, 1))),
        ("30d", (date(2025, 3, 2), date(2025, 4, 1))),
        ("month", (date(2025, 3, 1), date(2025, 4, 1))),
        ("all", None),
    ],
)
def test_period_dates(period: str, expected: tuple[date, date] | None) -> None:
    assert period_dates(period, TODAY) == expected  # type: ignore[arg-type]


def test_previous_window_rolling_and_calendar_month() -> None:
    assert previous_dates((date(2025, 3, 25), date(2025, 4, 1)), calendar_month=False) == (
        date(2025, 3, 18),
        date(2025, 3, 25),
    )
    assert previous_dates((date(2025, 3, 31), date(2025, 4, 1)), calendar_month=False) == (
        date(2025, 3, 30),
        date(2025, 3, 31),
    )
    # 10 elapsed days of May → first 10 days of April.
    assert previous_dates((date(2025, 5, 1), date(2025, 5, 11)), calendar_month=True) == (
        date(2025, 4, 1),
        date(2025, 4, 11),
    )
    # 31 elapsed days of March → February, truncated at its end (not spilling into March).
    assert previous_dates((date(2025, 3, 1), date(2025, 4, 1)), calendar_month=True) == (
        date(2025, 2, 1),
        date(2025, 3, 1),
    )
    # January → previous December across the year boundary.
    assert previous_dates((date(2025, 1, 1), date(2025, 1, 6)), calendar_month=True) == (
        date(2024, 12, 1),
        date(2024, 12, 6),
    )


def test_hand_computed_period_with_unclosed_volume_fees_and_warmup() -> None:
    deals = [
        DealStat("sell", Decimal("1000"), Decimal("40"), Decimal("0.25"), Decimal("10")),
        DealStat("buy", Decimal("780"), Decimal("39")),
    ]
    stats = compute_stats(deals, Decimal("39"), Decimal("41.65"))
    assert stats.avg_sell == 40 and stats.avg_buy == 39
    assert stats.matched_usdt == 20 and stats.unclosed_usdt == 5
    assert quantize(stats.spread_pct, SIX) == Decimal("2.564103")
    assert quantize(stats.gross_usdt, SIX) == Decimal("0.512821")
    assert stats.exchange_fees_usdt == Decimal("0.2")
    assert quantize(stats.bank_fees_usdt, SIX) == Decimal("0.205128")
    assert stats.warm_usdt == 1
    assert stats.net_usdt is not None and stats.net_uah is not None
    assert quantize(stats.net_usdt, SIX) == Decimal("-0.892308")
    assert quantize(stats.net_uah, Decimal("0.01")) == Decimal("-34.80")
    assert stats.total_fees_uah == Decimal("10") + Decimal("0.25") * 39

    # Aggregated path gives identical results.
    sell = DirectionStats(Decimal("25"), Decimal("1000"), Decimal("0.25"), Decimal("10"), 1)
    buy = DirectionStats(Decimal("20"), Decimal("780"), Decimal("0"), Decimal("0"), 1)
    assert compute_stats_from_totals(sell, buy, Decimal("39"), Decimal("41.65")) == stats


def test_no_sells_warmup_only_and_nothing() -> None:
    only_buys = compute_stats(
        [DealStat("buy", Decimal("400"), Decimal("40"))], Decimal(0), Decimal("41")
    )
    assert only_buys.matched_usdt == 0 and only_buys.net_usdt is None
    assert only_buys.conversion_rate == 40

    warm_only = compute_stats_from_totals(
        EMPTY_DIRECTION, EMPTY_DIRECTION, Decimal("83.30"), Decimal("41.65")
    )
    assert warm_only.net_usdt == Decimal("-2") and warm_only.net_uah == Decimal("-83.30")

    nothing = compute_stats_from_totals(EMPTY_DIRECTION, EMPTY_DIRECTION, Decimal(0), Decimal(0))
    assert nothing.net_usdt is None and nothing.net_uah is None
    assert nothing.conversion_rate == 1
