from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal

from app.domain.fees import Direction
from app.domain.money import money_context

ZERO = Decimal("0")
HUNDRED = Decimal("100")
ONE = Decimal("1")


@dataclass(frozen=True)
class DealStat:
    direction: Direction
    uah_amount: Decimal
    price: Decimal
    ex_fee_usdt: Decimal = ZERO
    bank_fees_uah: Decimal = ZERO


@dataclass(frozen=True)
class DirectionStats:
    qty_usdt: Decimal
    uah: Decimal
    ex_fees_usdt: Decimal
    bank_fees_uah: Decimal
    count: int


@dataclass(frozen=True)
class PeriodStats:
    sell: DirectionStats
    buy: DirectionStats
    avg_sell: Decimal
    avg_buy: Decimal
    spread: Decimal
    spread_pct: Decimal
    matched_usdt: Decimal
    unclosed_usdt: Decimal
    conversion_rate: Decimal
    gross_usdt: Decimal
    exchange_fees_usdt: Decimal
    bank_fees_usdt: Decimal
    warm_uah: Decimal
    warm_usdt: Decimal
    net_usdt: Decimal | None
    net_uah: Decimal | None
    turnover_uah: Decimal
    turnover_usdt: Decimal
    total_fees_uah: Decimal


def _direction_stats(deals: Iterable[DealStat], direction: Direction) -> DirectionStats:
    qty = ZERO
    uah = ZERO
    exchange_fees = ZERO
    bank_fees = ZERO
    count = 0
    with money_context():
        for deal in deals:
            if deal.direction != direction:
                continue
            count += 1
            if deal.price > ZERO:
                qty += deal.uah_amount / deal.price
            uah += deal.uah_amount
            exchange_fees += deal.ex_fee_usdt
            bank_fees += deal.bank_fees_uah
    return DirectionStats(qty, uah, exchange_fees, bank_fees, count)


def compute_stats(
    deals: Iterable[DealStat],
    warm_uah: Decimal,
    usdt_rate: Decimal,
) -> PeriodStats:
    deal_rows = tuple(deals)
    sell = _direction_stats(deal_rows, "sell")
    buy = _direction_stats(deal_rows, "buy")
    return compute_stats_from_totals(sell, buy, warm_uah, usdt_rate)


def add_direction_stats(left: DirectionStats, right: DirectionStats) -> DirectionStats:
    with money_context():
        return DirectionStats(
            qty_usdt=left.qty_usdt + right.qty_usdt,
            uah=left.uah + right.uah,
            ex_fees_usdt=left.ex_fees_usdt + right.ex_fees_usdt,
            bank_fees_uah=left.bank_fees_uah + right.bank_fees_uah,
            count=left.count + right.count,
        )


EMPTY_DIRECTION = DirectionStats(ZERO, ZERO, ZERO, ZERO, 0)


def compute_stats_from_totals(
    sell: DirectionStats,
    buy: DirectionStats,
    warm_uah: Decimal,
    usdt_rate: Decimal,
) -> PeriodStats:
    """Same formulas as ``compute_stats`` but from pre-aggregated (SQL) per-direction totals."""
    with money_context():
        avg_sell = sell.uah / sell.qty_usdt if sell.qty_usdt > ZERO else ZERO
        avg_buy = buy.uah / buy.qty_usdt if buy.qty_usdt > ZERO else ZERO
        spread = avg_sell - avg_buy if avg_sell > ZERO and avg_buy > ZERO else ZERO
        spread_pct = spread / avg_buy * HUNDRED if avg_buy > ZERO else ZERO
        matched = min(sell.qty_usdt, buy.qty_usdt)
        unclosed = abs(sell.qty_usdt - buy.qty_usdt)
        conversion = avg_buy or avg_sell or usdt_rate or ONE
        gross = matched * spread / avg_buy if matched > ZERO and avg_buy > ZERO else ZERO
        exchange_fees = (
            sell.ex_fees_usdt * matched / sell.qty_usdt if sell.qty_usdt > ZERO else ZERO
        ) + (buy.ex_fees_usdt * matched / buy.qty_usdt if buy.qty_usdt > ZERO else ZERO)
        bank_fees = (
            sell.bank_fees_uah * matched / sell.qty_usdt if sell.qty_usdt > ZERO else ZERO
        ) + (buy.bank_fees_uah * matched / buy.qty_usdt if buy.qty_usdt > ZERO else ZERO)
        bank_fees /= conversion
        warm_usdt = warm_uah / conversion
        has_closed_volume_or_warm_spend = matched > ZERO or warm_uah > ZERO
        net = (
            gross - exchange_fees - bank_fees - warm_usdt
            if has_closed_volume_or_warm_spend
            else None
        )
        net_uah = net * conversion if net is not None else None
        turnover_uah = sell.uah + buy.uah
        turnover_usdt = sell.qty_usdt + buy.qty_usdt
        total_fees_uah = (
            sell.bank_fees_uah
            + buy.bank_fees_uah
            + (sell.ex_fees_usdt + buy.ex_fees_usdt) * conversion
        )
    return PeriodStats(
        sell=sell,
        buy=buy,
        avg_sell=avg_sell,
        avg_buy=avg_buy,
        spread=spread,
        spread_pct=spread_pct,
        matched_usdt=matched,
        unclosed_usdt=unclosed,
        conversion_rate=conversion,
        gross_usdt=gross,
        exchange_fees_usdt=exchange_fees,
        bank_fees_usdt=bank_fees,
        warm_uah=warm_uah,
        warm_usdt=warm_usdt,
        net_usdt=net,
        net_uah=net_uah,
        turnover_uah=turnover_uah,
        turnover_usdt=turnover_usdt,
        total_fees_uah=total_fees_uah,
    )
