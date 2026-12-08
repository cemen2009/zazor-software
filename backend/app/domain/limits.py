from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

from app.domain.fees import Direction
from app.domain.money import money_context

TurnoverMode = Literal["in", "out", "both"]
Tone = Literal["none", "pos", "warn", "neg"]
ZERO = Decimal("0")
HUNDRED = Decimal("100")


@dataclass(frozen=True)
class UsageAllocation:
    direction: Direction
    amount: Decimal
    deal_id: str | None = None


@dataclass(frozen=True)
class Usage:
    turnover: Decimal
    ops: int


def direction_counts(direction: Direction, mode: TurnoverMode) -> bool:
    if mode == "both":
        return True
    if mode == "in":
        return direction == "sell"
    if mode == "out":
        return direction == "buy"
    raise ValueError(f"Unsupported turnover mode: {mode}")


def calculate_usage(
    allocations: Iterable[UsageAllocation],
    mode: TurnoverMode,
    *,
    is_fop: bool = False,
    exclude_deal_id: str | None = None,
) -> Usage:
    effective_mode: TurnoverMode = "in" if is_fop else mode
    turnover = ZERO
    ops = 0
    with money_context():
        for allocation in allocations:
            if exclude_deal_id is not None and allocation.deal_id == exclude_deal_id:
                continue
            ops += 1
            if direction_counts(allocation.direction, effective_mode):
                turnover += allocation.amount
    return Usage(turnover=turnover, ops=ops)


def limit_tone(used: Decimal, limit: Decimal, warn_pct: int) -> Tone:
    if limit == ZERO:
        return "none"
    with money_context():
        percentage = used / limit * HUNDRED
    if percentage > HUNDRED:
        return "neg"
    if percentage >= Decimal(warn_pct):
        return "warn"
    return "pos"


def overall_tone(tones: Iterable[Tone]) -> Tone:
    priority: dict[Tone, int] = {"none": 0, "pos": 1, "warn": 2, "neg": 3}
    present = list(tones)
    if not present or all(tone == "none" for tone in present):
        return "none"
    return max((tone for tone in present if tone != "none"), key=priority.__getitem__)
