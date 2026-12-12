from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import Date, and_, case, cast, delete, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.cards.models import Card, LimitGroup
from app.modules.deals.models import Deal, DealAllocation
from app.modules.plans.models import Plan


async def list_plans(
    session: AsyncSession,
    owner_id: UUID,
    date_from: date,
    date_to: date,
) -> list[Plan]:
    statement = (
        select(Plan)
        .where(Plan.owner_id == owner_id, Plan.date >= date_from, Plan.date < date_to)
        .order_by(Plan.date, Plan.card_id)
    )
    return list((await session.scalars(statement)).all())


async def fact_by_card_day(
    session: AsyncSession,
    owner_id: UUID,
    start: datetime,
    end: datetime,
    *,
    timezone_name: str,
    mode: str,
) -> list[tuple[date, UUID, Decimal]]:
    """Σ allocation amounts per (local date, card); FOP cards always count inbound (sell)."""
    local_day = cast(func.timezone(timezone_name, Deal.ts), Date)
    effective_mode = case((Card.is_fop, "in"), else_=mode)
    counts = or_(
        effective_mode == "both",
        and_(effective_mode == "in", Deal.direction == "sell"),
        and_(effective_mode == "out", Deal.direction == "buy"),
    )
    statement = (
        select(local_day, DealAllocation.card_id, func.sum(DealAllocation.amount))
        .select_from(DealAllocation)
        .join(Deal, Deal.id == DealAllocation.deal_id)
        .join(Card, Card.id == DealAllocation.card_id)
        .where(
            DealAllocation.owner_id == owner_id,
            Deal.owner_id == owner_id,
            Card.owner_id == owner_id,
            Deal.status == "active",
            Deal.settlement == "cards",
            Deal.ts >= start,
            Deal.ts < end,
            counts,
        )
        .group_by(local_day, DealAllocation.card_id)
        .order_by(local_day, DealAllocation.card_id)
    )
    return [(row[0], row[1], Decimal(row[2])) for row in (await session.execute(statement)).all()]


async def owner_limit_groups(session: AsyncSession, owner_id: UUID) -> list[LimitGroup]:
    statement = select(LimitGroup).where(LimitGroup.owner_id == owner_id).order_by(LimitGroup.id)
    return list((await session.scalars(statement)).all())


async def owned_card_ids(session: AsyncSession, owner_id: UUID, card_ids: set[UUID]) -> set[UUID]:
    if not card_ids:
        return set()
    statement = select(Card.id).where(Card.owner_id == owner_id, Card.id.in_(card_ids))
    return set((await session.scalars(statement)).all())


async def upsert_plan(
    session: AsyncSession,
    owner_id: UUID,
    day: date,
    card_id: UUID,
    amount: Decimal,
    comment: str | None,
    done: bool,
) -> None:
    statement = insert(Plan).values(
        owner_id=owner_id, date=day, card_id=card_id, amount=amount, comment=comment, done=done
    )
    statement = statement.on_conflict_do_update(
        index_elements=[Plan.owner_id, Plan.date, Plan.card_id],
        set_={"amount": amount, "comment": comment, "done": done},
    )
    await session.execute(statement)


async def delete_plan(session: AsyncSession, owner_id: UUID, day: date, card_id: UUID) -> None:
    await session.execute(
        delete(Plan).where(Plan.owner_id == owner_id, Plan.date == day, Plan.card_id == card_id)
    )
