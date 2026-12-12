from datetime import date

from app.modules.settings.schemas import CamelModel, DecimalOut


class StatsBlock(CamelModel):
    date_from: date | None
    date_to: date | None
    count: int
    sell_count: int
    buy_count: int
    sell_qty: DecimalOut
    buy_qty: DecimalOut
    sell_uah: DecimalOut
    buy_uah: DecimalOut
    avg_sell: DecimalOut
    avg_buy: DecimalOut
    spread: DecimalOut
    spread_pct: DecimalOut
    matched: DecimalOut
    unclosed: DecimalOut
    conversion_rate: DecimalOut
    gross: DecimalOut
    exch_fees: DecimalOut
    bank_fees_usdt: DecimalOut
    warm_uah: DecimalOut
    warm_usdt: DecimalOut
    net: DecimalOut | None
    net_uah: DecimalOut | None
    turnover_uah: DecimalOut
    turnover_usdt: DecimalOut
    total_fees_uah: DecimalOut


class StatsResponse(CamelModel):
    current: StatsBlock
    previous: StatsBlock | None


class StatsSeriesResponse(CamelModel):
    items: list[StatsBlock]
