from datetime import datetime
from uuid import UUID

from sqlalchemy import String, and_, cast, delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.cards.models import Card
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


async def list_deals(
    session: AsyncSession,
    owner_id: UUID,
    *,
    from_ts: datetime | None,
    to_ts: datetime | None,
    platform: str | None,
    direction: str | None,
    card_id: UUID | None,
    query: str | None,
    include_voided: bool,
    before: tuple[datetime, UUID] | None,
    limit: int,
) -> list[Deal]:
    statement = select(Deal).where(Deal.owner_id == owner_id)
    if not include_voided:
        statement = statement.where(Deal.status == "active")
    if from_ts is not None:
        statement = statement.where(Deal.ts >= from_ts)
    if to_ts is not None:
        statement = statement.where(Deal.ts < to_ts)
    if platform is not None:
        statement = statement.where(Deal.platform == platform)
    if direction is not None:
        statement = statement.where(Deal.direction == direction)
    if card_id is not None:
        statement = statement.where(
            Deal.id.in_(
                select(DealAllocation.deal_id).where(
                    DealAllocation.owner_id == owner_id,
                    DealAllocation.card_id == card_id,
                )
            )
        )
    if query:
        pattern = f"%{query}%"
        statement = statement.where(
            or_(
                Deal.counterparty.ilike(pattern),
                Deal.memo.ilike(pattern),
                cast(Deal.id, String).ilike(pattern),
            )
        )
    if before is not None:
        before_ts, before_id = before
        statement = statement.where(
            or_(Deal.ts < before_ts, and_(Deal.ts == before_ts, Deal.id < before_id))
        )
    statement = statement.order_by(Deal.ts.desc(), Deal.id.desc()).limit(limit)
    return list((await session.scalars(statement)).all())


async def increment_version(session: AsyncSession, deal: Deal) -> None:
    deal.version += 1
