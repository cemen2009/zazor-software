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
            func.coalesce(func.sum(DealAllocation.amount).filter(day_sell), 0).label("day_sell"),
            func.coalesce(func.sum(DealAllocation.amount).filter(day_buy), 0).label("day_buy"),
            func.coalesce(func.sum(DealAllocation.amount).filter(month_sell), 0).label(
                "month_sell"
            ),
            func.coalesce(func.sum(DealAllocation.amount).filter(month_buy), 0).label("month_buy"),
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


def metric_tones(usage: GroupUsage, group: LimitGroup) -> tuple[Tone, Tone, Tone, Tone]:
    """Tone of (day turnover, month turnover, day ops, month ops)."""
    return (
        limit_tone(usage.day.turnover, group.daily_limit, group.warn_pct),
        limit_tone(usage.month.turnover, group.monthly_limit, group.warn_pct),
        limit_tone(Decimal(usage.day.ops), Decimal(group.daily_ops), group.warn_pct),
        limit_tone(Decimal(usage.month.ops), Decimal(group.monthly_ops), group.warn_pct),
    )


def card_usage_tone(usage: GroupUsage, group: LimitGroup) -> Tone:
    metrics = (
        (usage.day.turnover, group.daily_limit),
        (usage.month.turnover, group.monthly_limit),
        (Decimal(usage.day.ops), Decimal(group.daily_ops)),
        (Decimal(usage.month.ops), Decimal(group.monthly_ops)),
    )
    tones = [limit_tone(used, limit, group.warn_pct) for used, limit in metrics]
    return overall_tone(tones)


@dataclass(frozen=True)
class LimitWarning:
    code: str
    limit_group_id: UUID
    used: Decimal
    limit: Decimal
    pct: Decimal
    tone: Tone


@dataclass(frozen=True)
class DealLimitProjection:
    warnings: list[LimitWarning]
    usage_after: dict[UUID, GroupUsage]


async def project_deal_limits(
    session: AsyncSession,
    owner_id: UUID,
    groups: Sequence[LimitGroup],
    proposed: Sequence[tuple[UUID, Direction, Decimal]],
    at: datetime,
    *,
    timezone_name: str,
    mode: TurnoverMode,
    exclude_deal_id: UUID | None = None,
) -> DealLimitProjection:
    """Usage of every touched group after adding ``proposed`` allocations, plus warnings.

    ``proposed`` items are ``(limit_group_id, direction, allocation_amount)``.
    """
    usage_by_group = await aggregate_group_usage(
        session,
        owner_id,
        groups,
        at,
        timezone_name=timezone_name,
        mode=mode,
        exclude_deal_id=exclude_deal_id,
    )
    warnings: list[LimitWarning] = []
    usage_after: dict[UUID, GroupUsage] = {}
    for group in groups:
        current = usage_by_group[group.id]
        additions = [(d, a) for group_id, d, a in proposed if group_id == group.id]
        effective_mode: TurnoverMode = "in" if group.kind == "fop" else mode
        with money_context():
            added_turnover = sum(
                (a for d, a in additions if direction_counts(d, effective_mode)),
                ZERO,
            )
            after = GroupUsage(
                day=Usage(current.day.turnover + added_turnover, current.day.ops + len(additions)),
                month=Usage(
                    current.month.turnover + added_turnover,
                    current.month.ops + len(additions),
                ),
            )
        usage_after[group.id] = after
        metrics = (
            ("LIMIT_DAILY_TURNOVER", after.day.turnover, group.daily_limit),
            ("LIMIT_MONTHLY_TURNOVER", after.month.turnover, group.monthly_limit),
            ("LIMIT_DAILY_OPS", Decimal(after.day.ops), Decimal(group.daily_ops)),
            ("LIMIT_MONTHLY_OPS", Decimal(after.month.ops), Decimal(group.monthly_ops)),
        )
        for code, used, limit in metrics:
            tone = limit_tone(used, limit, group.warn_pct)
            if tone not in {"warn", "neg"}:
                continue
            with money_context():
                pct = used / limit * Decimal("100")
            warnings.append(LimitWarning(code, group.id, used, limit, pct, tone))
    return DealLimitProjection(warnings=warnings, usage_after=usage_after)
