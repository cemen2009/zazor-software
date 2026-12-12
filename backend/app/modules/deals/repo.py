from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import ColumnElement, String, and_, case, cast, delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.cards.models import Card, LimitGroup
from app.modules.deals.models import Deal, DealAllocation
from app.modules.settings.models import UserSettings


async def get_settings(session: AsyncSession, owner_id: UUID) -> UserSettings | None:
    return await session.get(UserSettings, owner_id)


async def get_deal(
    session: AsyncSession,
    owner_id: UUID,
    deal_id: UUID,
    *,
    for_update: bool = False,
) -> Deal | None:
    statement = select(Deal).where(Deal.owner_id == owner_id, Deal.id == deal_id)
    if for_update:
        statement = statement.with_for_update()
    return await session.scalar(statement)


async def get_deal_by_idempotency_key(
    session: AsyncSession,
    owner_id: UUID,
    idempotency_key: str,
) -> Deal | None:
    return await session.scalar(
        select(Deal).where(
            Deal.owner_id == owner_id,
            Deal.idempotency_key == idempotency_key,
        )
    )


async def get_allocations(
    session: AsyncSession,
    owner_id: UUID,
    deal_id: UUID,
) -> list[DealAllocation]:
    statement = (
        select(DealAllocation)
        .where(DealAllocation.owner_id == owner_id, DealAllocation.deal_id == deal_id)
        .order_by(DealAllocation.id)
    )
    return list((await session.scalars(statement)).all())


async def get_allocations_for_deals(
    session: AsyncSession,
    owner_id: UUID,
    deal_ids: set[UUID],
) -> dict[UUID, list[DealAllocation]]:
    if not deal_ids:
        return {}
    statement = (
        select(DealAllocation)
        .where(
            DealAllocation.owner_id == owner_id,
            DealAllocation.deal_id.in_(deal_ids),
        )
        .order_by(DealAllocation.deal_id, DealAllocation.id)
    )
    grouped: dict[UUID, list[DealAllocation]] = {deal_id: [] for deal_id in deal_ids}
    for allocation in (await session.scalars(statement)).all():
        grouped[allocation.deal_id].append(allocation)
    return grouped


async def get_cards(
    session: AsyncSession,
    owner_id: UUID,
    card_ids: set[UUID],
) -> dict[UUID, Card]:
    if not card_ids:
        return {}
    cards = (
        await session.scalars(select(Card).where(Card.owner_id == owner_id, Card.id.in_(card_ids)))
    ).all()
    return {card.id: card for card in cards}


async def get_limit_groups(
    session: AsyncSession,
    owner_id: UUID,
    group_ids: set[UUID],
) -> list[LimitGroup]:
    if not group_ids:
        return []
    statement = (
        select(LimitGroup)
        .where(LimitGroup.owner_id == owner_id, LimitGroup.id.in_(group_ids))
        .order_by(LimitGroup.id)
    )
    return list((await session.scalars(statement)).all())


async def insert_deal(
    session: AsyncSession,
    deal: Deal,
    allocations: list[DealAllocation],
) -> Deal:
    session.add(deal)
    await session.flush()
    for allocation in allocations:
        allocation.deal_id = deal.id
    session.add_all(allocations)
    await session.flush()
    return deal


async def replace_allocations(
    session: AsyncSession,
    owner_id: UUID,
    deal_id: UUID,
    allocations: list[DealAllocation],
) -> None:
    await session.execute(
        delete(DealAllocation).where(
            DealAllocation.owner_id == owner_id,
            DealAllocation.deal_id == deal_id,
        )
    )
    for allocation in allocations:
        allocation.deal_id = deal_id
    session.add_all(allocations)
    await session.flush()


@dataclass(frozen=True)
class DealFilters:
    from_ts: datetime | None = None
    to_ts: datetime | None = None
    platform: str | None = None
    direction: str | None = None
    settlement: str | None = None
    card_id: UUID | None = None
    query: str | None = None
    include_voided: bool = False


def _filtered(owner_id: UUID, filters: DealFilters) -> list[ColumnElement[bool]]:
    conditions: list[ColumnElement[bool]] = [Deal.owner_id == owner_id]
    if not filters.include_voided:
        conditions.append(Deal.status == "active")
    if filters.from_ts is not None:
        conditions.append(Deal.ts >= filters.from_ts)
    if filters.to_ts is not None:
        conditions.append(Deal.ts < filters.to_ts)
    if filters.platform is not None:
        conditions.append(Deal.platform == filters.platform)
    if filters.direction is not None:
        conditions.append(Deal.direction == filters.direction)
    if filters.settlement is not None:
        conditions.append(Deal.settlement == filters.settlement)
    if filters.card_id is not None:
        conditions.append(
            Deal.id.in_(
                select(DealAllocation.deal_id).where(
                    DealAllocation.owner_id == owner_id,
                    DealAllocation.card_id == filters.card_id,
                )
            )
        )
    if filters.query:
        pattern = f"%{filters.query}%"
        conditions.append(
            or_(
                Deal.counterparty.ilike(pattern),
                Deal.memo.ilike(pattern),
                cast(Deal.id, String).ilike(pattern),
            )
        )
    return conditions


async def list_deals(
    session: AsyncSession,
    owner_id: UUID,
    filters: DealFilters,
    *,
    before: tuple[datetime, UUID] | None,
    limit: int,
) -> list[Deal]:
    statement = select(Deal).where(*_filtered(owner_id, filters))
    if before is not None:
        before_ts, before_id = before
        statement = statement.where(
            or_(Deal.ts < before_ts, and_(Deal.ts == before_ts, Deal.id < before_id))
        )
    statement = statement.order_by(Deal.ts.desc(), Deal.id.desc()).limit(limit)
    return list((await session.scalars(statement)).all())


async def summarize_deals(
    session: AsyncSession, owner_id: UUID, filters: DealFilters
) -> tuple[int, int, Decimal, Decimal, Decimal]:
    """(count, sell_count, Σ uah, Σ qty_usdt, Σ bank fees) over the whole filtered set."""
    fees = (
        select(DealAllocation.deal_id, func.sum(DealAllocation.fee).label("fee"))
        .where(DealAllocation.owner_id == owner_id)
        .group_by(DealAllocation.deal_id)
        .subquery()
    )
    row = (
        await session.execute(
            select(
                func.count(Deal.id),
                func.count(Deal.id).filter(Deal.direction == "sell"),
                func.coalesce(func.sum(Deal.uah_amount), 0),
                func.coalesce(func.sum(Deal.uah_amount / Deal.price), 0),
                func.coalesce(
                    func.sum(
                        case((Deal.settlement == "cards", func.coalesce(fees.c.fee, 0)), else_=0)
                    ),
                    0,
                ),
            )
            .outerjoin(fees, fees.c.deal_id == Deal.id)
            .where(*_filtered(owner_id, filters))
        )
    ).one()
    return int(row[0]), int(row[1]), Decimal(row[2]), Decimal(row[3]), Decimal(row[4])


async def increment_version(session: AsyncSession, deal: Deal) -> None:
    deal.version += 1
