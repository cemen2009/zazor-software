from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

from app.domain.money import money_context

Direction = Literal["sell", "buy"]
ExchangeFeeMode = Literal["none", "maker", "taker", "custom"]
CustomFeeUnit = Literal["pct", "usdt"]
Settlement = Literal["cards", "transit"]
ZERO = Decimal("0")
HUNDRED = Decimal("100")


@dataclass(frozen=True)
class DealFees:
    qty_usdt: Decimal
    ex_fee_usdt: Decimal
    bank_fees_uah: Decimal
    usdt_net: Decimal
    uah_net: Decimal
    real_price: Decimal


def quantity_usdt(uah_amount: Decimal, price: Decimal) -> Decimal:
    if price <= ZERO:
        return ZERO
    with money_context():
        return uah_amount / price


def exchange_fee_usdt(
    qty_usdt: Decimal,
    mode: ExchangeFeeMode,
    maker_pct: Decimal = ZERO,
    taker_usdt: Decimal = ZERO,
    custom: Decimal = ZERO,
    custom_unit: CustomFeeUnit = "pct",
) -> Decimal:
    with money_context():
        if mode == "none":
            return ZERO
        if mode == "maker":
            return qty_usdt * maker_pct / HUNDRED
        if mode == "taker":
            return taker_usdt if qty_usdt > ZERO else ZERO
        if mode == "custom":
            return qty_usdt * custom / HUNDRED if custom_unit == "pct" else custom
    raise ValueError(f"Unsupported exchange fee mode: {mode}")


def calculate_deal_fees(
    *,
    uah_amount: Decimal,
    price: Decimal,
    direction: Direction,
    ex_fee_mode: ExchangeFeeMode,
    maker_pct: Decimal = ZERO,
    taker_usdt: Decimal = ZERO,
    ex_fee_custom: Decimal = ZERO,
    ex_fee_custom_unit: CustomFeeUnit = "pct",
    settlement: Settlement = "cards",
    allocation_fees: Iterable[Decimal] = (),
) -> DealFees:
    qty = quantity_usdt(uah_amount, price)
    ex_fee = exchange_fee_usdt(
        qty,
        ex_fee_mode,
        maker_pct,
        taker_usdt,
        ex_fee_custom,
        ex_fee_custom_unit,
    )
    bank_fees = sum(allocation_fees, ZERO) if settlement == "cards" else ZERO
    with money_context():
        if direction == "sell":
            usdt_net = qty + ex_fee
            uah_net = uah_amount - bank_fees
        elif direction == "buy":
            usdt_net = qty - ex_fee
            uah_net = uah_amount + bank_fees
        else:
            raise ValueError(f"Unsupported direction: {direction}")
        real_price = uah_net / usdt_net if usdt_net > ZERO else ZERO
    return DealFees(qty, ex_fee, bank_fees, usdt_net, uah_net, real_price)
