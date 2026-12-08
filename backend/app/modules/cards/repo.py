from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.cards.models import BalanceCheckpoint, Card, LimitGroup
from app.modules.deals.models import DealAllocation


async def list_cards(
    session: AsyncSession,
    owner_id: UUID,
    include_archived: bool,
) -> list[tuple[Card, LimitGroup]]:
    statement = (
        select(Card, LimitGroup)
        .join(LimitGroup, LimitGroup.id == Card.limit_group_id)
        .where(Card.owner_id == owner_id, LimitGroup.owner_id == owner_id)
    )
    if not include_archived:
        statement = statement.where(Card.status != "archived")
    statement = statement.order_by(Card.created_at, Card.id)
    return list((await session.execute(statement)).all())


async def get_card(
    session: AsyncSession,
    owner_id: UUID,
    card_id: UUID,
    *,
    for_update: bool = False,
) -> tuple[Card, LimitGroup] | None:
    statement = (
        select(Card, LimitGroup)
        .join(LimitGroup, LimitGroup.id == Card.limit_group_id)
        .where(
            Card.owner_id == owner_id,
            Card.id == card_id,
            LimitGroup.owner_id == owner_id,
        )
    )
    if for_update:
        statement = statement.with_for_update(of=Card)
    return (await session.execute(statement)).one_or_none()


async def get_limit_group(
    session: AsyncSession,
    owner_id: UUID,
    group_id: UUID,
    *,
    for_update: bool = False,
) -> LimitGroup | None:
    statement = select(LimitGroup).where(
        LimitGroup.owner_id == owner_id,
        LimitGroup.id == group_id,
    )
    if for_update:
        statement = statement.with_for_update()
    return await session.scalar(statement)


async def get_bank_group(
    session: AsyncSession,
    owner_id: UUID,
    bank: str,
) -> LimitGroup | None:
    return await session.scalar(
        select(LimitGroup).where(
            LimitGroup.owner_id == owner_id,
            LimitGroup.kind == "bank",
            LimitGroup.bank == bank,
        )
    )


async def create_card(
    session: AsyncSession,
    *,
    owner_id: UUID,
    bank: str,
    is_fop: bool,
    daily_limit: Decimal,
    monthly_limit: Decimal,
    daily_ops: int,
    monthly_ops: int,
    warn_pct: int,
    initial_balance: Decimal,
    card_values: dict[str, object],
) -> tuple[Card, LimitGroup]:
    group = None if is_fop else await get_bank_group(session, owner_id, bank)
    if group is None:
        group = LimitGroup(
            owner_id=owner_id,
            kind="fop" if is_fop else "bank",
            bank=bank,
            daily_limit=daily_limit,
            monthly_limit=monthly_limit,
            daily_ops=daily_ops,
            monthly_ops=monthly_ops,
            warn_pct=warn_pct,
        )
        session.add(group)
        await session.flush()

    card = Card(
        owner_id=owner_id,
        limit_group_id=group.id,
        bank=bank,
        is_fop=is_fop,
        **card_values,
    )
    session.add(card)
    await session.flush()
    session.add(
        BalanceCheckpoint(
            owner_id=owner_id,
            subject_type="card",
            card_id=card.id,
            amount=initial_balance,
            as_of=datetime.now(UTC),
        )
    )
    await session.flush()
    return card, group


async def has_allocations(session: AsyncSession, owner_id: UUID, card_id: UUID) -> bool:
    return bool(
        await session.scalar(
            select(
                exists().where(
                    DealAllocation.owner_id == owner_id,
                    DealAllocation.card_id == card_id,
                )
            )
        )
    )


async def add_balance_checkpoint(
    session: AsyncSession,
    owner_id: UUID,
    card_id: UUID,
    amount: Decimal,
) -> BalanceCheckpoint:
    checkpoint = BalanceCheckpoint(
        owner_id=owner_id,
        subject_type="card",
        card_id=card_id,
        amount=amount,
        as_of=datetime.now(UTC),
    )
    session.add(checkpoint)
    await session.flush()
    return checkpoint
