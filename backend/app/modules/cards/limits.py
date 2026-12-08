from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.fees import Direction
from app.domain.limits import Tone, TurnoverMode, Usage, direction_counts, limit_tone, overall_tone
from app.domain.money import money_context
from app.domain.time import day_bounds, month_bounds
from app.modules.cards.models import Card, LimitGroup
from app.modules.deals.models import Deal, DealAllocation

ZERO = Decimal("0")


@dataclass(frozen=True)
class GroupUsage:
    day: Usage
    month: Usage


async def aggregate_group_usage(
    session: AsyncSession,
    owner_id: UUID,
    groups: Sequence[LimitGroup],
    at: datetime,
    *,
    timezone_name: str,
    mode: TurnoverMode,
    exclude_deal_id: UUID | None = None,
) -> dict[UUID, GroupUsage]:
    if not groups:
        return {}
    group_ids = {group.id for group in groups}
    day_start, day_end = day_bounds(at, timezone_name)
    month_start, month_end = month_bounds(at, timezone_name)
    day_window = and_(Deal.ts >= day_start, Deal.ts < day_end)
    month_window = and_(Deal.ts >= month_start, Deal.ts < month_end)
    day_sell = and_(day_window, Deal.direction == "sell")
    day_buy = and_(day_window, Deal.direction == "buy")
    month_sell = and_(month_window, Deal.direction == "sell")
    month_buy = and_(month_window, Deal.direction == "buy")
    statement = (
        select(
            Card.limit_group_id,
            func.count(DealAllocation.id).filter(day_window).label("day_ops"),
            func.count(DealAllocation.id).filter(month_window).label("month_ops"),
            func.coalesce(func.sum(DealAllocation.amount).filter(day_sell), 0).label(
                "day_sell"
            ),
            func.coalesce(func.sum(DealAllocation.amount).filter(day_buy), 0).label("day_buy"),
            func.coalesce(func.sum(DealAllocation.amount).filter(month_sell), 0).label(
                "month_sell"
            ),
            func.coalesce(func.sum(DealAllocation.amount).filter(month_buy), 0).label(
                "month_buy"
            ),
        )
        .select_from(DealAllocation)
        .join(Deal, Deal.id == DealAllocation.deal_id)
        .join(Card, Card.id == DealAllocation.card_id)
        .where(
            DealAllocation.owner_id == owner_id,
            Card.owner_id == owner_id,
            Card.limit_group_id.in_(group_ids),
            Deal.owner_id == owner_id,
            Deal.status == "active",
            Deal.settlement == "cards",
            Deal.ts >= month_start,
            Deal.ts < month_end,
        )
        .group_by(Card.limit_group_id)
    )
    if exclude_deal_id is not None:
        statement = statement.where(Deal.id != exclude_deal_id)

    rows = (await session.execute(statement)).all()
    aggregates = {row[0]: row for row in rows}
    results: dict[UUID, GroupUsage] = {}
    for group in groups:
        aggregate = aggregates.get(group.id)
        if aggregate is None:
            results[group.id] = GroupUsage(Usage(ZERO, 0), Usage(ZERO, 0))
            continue
        results[group.id] = GroupUsage(
            day=Usage(
                turnover=_turnover(
                    _sum(aggregate[3]),
                    _sum(aggregate[4]),
                    mode,
                    group.kind == "fop",
                ),
                ops=aggregate[1],
            ),
            month=Usage(
                turnover=_turnover(
                    _sum(aggregate[5]),
                    _sum(aggregate[6]),
                    mode,
                    group.kind == "fop",
                ),
                ops=aggregate[2],
            ),
        )
    return results


def _sum(value: Decimal | int | None) -> Decimal:
    if value is None:
        return ZERO
    return Decimal(value)


def _turnover(
    inbound: Decimal,
    outbound: Decimal,
    mode: TurnoverMode,
    is_fop: bool,
) -> Decimal:
    effective_mode: TurnoverMode = "in" if is_fop else mode
    if effective_mode == "in":
        return inbound
    if effective_mode == "out":
        return outbound
    return inbound + outbound


def card_usage_tone(usage: GroupUsage, group: LimitGroup) -> Tone:
    metrics = (
        (usage.day.turnover, group.daily_limit),
        (usage.month.turnover, group.monthly_limit),
        (Decimal(usage.day.ops), Decimal(group.daily_ops)),
        (Decimal(usage.month.ops), Decimal(group.monthly_ops)),
    )
    tones = [limit_tone(used, limit, group.warn_pct) for used, limit in metrics]
    return overall_tone(tones)


async def deal_limit_warnings(
    session: AsyncSession,
    owner_id: UUID,
    groups: Sequence[LimitGroup],
    proposed: Sequence[tuple[UUID, Direction, Decimal]],
    at: datetime,
    *,
    timezone_name: str,
    mode: TurnoverMode,
    exclude_deal_id: UUID | None = None,
) -> list[dict[str, str]]:
    group_ids = {group.id for group in groups}
    usage_by_group = await aggregate_group_usage(
        session,
        owner_id,
        groups,
        at,
        timezone_name=timezone_name,
        mode=mode,
        exclude_deal_id=exclude_deal_id,
    )
    group_by_id = {group.id: group for group in groups}
    proposed_by_group: dict[UUID, list[tuple[Direction, Decimal]]] = {
        group_id: [] for group_id in group_ids
    }
    for group_id, direction, amount in proposed:
        if group_id in proposed_by_group:
            proposed_by_group[group_id].append((direction, amount))

    warnings: list[dict[str, str]] = []
    for group_id, group in group_by_id.items():
        group_usage = usage_by_group[group_id]
        additions = proposed_by_group[group_id]
        effective_mode: TurnoverMode = "in" if group.kind == "fop" else mode
        added_turnover = sum(
            (
                amount
                for direction, amount in additions
                if direction_counts(direction, effective_mode)
            ),
            ZERO,
        )
        added_ops = len(additions)
        metrics = (
            (
                "LIMIT_DAILY_TURNOVER",
                group_usage.day.turnover + added_turnover,
                group.daily_limit,
            ),
            (
                "LIMIT_MONTHLY_TURNOVER",
                group_usage.month.turnover + added_turnover,
                group.monthly_limit,
            ),
            (
                "LIMIT_DAILY_OPS",
                Decimal(group_usage.day.ops + added_ops),
                Decimal(group.daily_ops),
            ),
            (
                "LIMIT_MONTHLY_OPS",
                Decimal(group_usage.month.ops + added_ops),
                Decimal(group.monthly_ops),
            ),
        )
        for code, used, limit in metrics:
            tone = limit_tone(used, limit, group.warn_pct)
            if tone not in {"warn", "neg"}:
                continue
            percentage = used / limit * Decimal("100") if limit > ZERO else ZERO
            with money_context():
                pct = format(percentage, "f")
            warnings.append(
                {
                    "code": code,
                    "limitGroupId": str(group.id),
                    "used": format(used, "f"),
                    "limit": format(limit, "f"),
                    "pct": pct,
                    "tone": tone,
                }
            )
    return warnings