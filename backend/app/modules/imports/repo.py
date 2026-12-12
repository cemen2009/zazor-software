"""Owner-scoped bulk reads/writes for export and import."""

from typing import Any
from uuid import UUID

from sqlalchemy import Select, delete, exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.cards.models import BalanceCheckpoint, Card, LimitGroup
from app.modules.deals.models import Deal, DealAllocation
from app.modules.plans.models import Plan, WarmNote
from app.modules.warmup.models import Expense


async def has_domain_data(session: AsyncSession, owner_id: UUID) -> bool:
    checks = [
        exists().where(model.owner_id == owner_id)
        for model in (Card, Deal, Expense, Plan, WarmNote, BalanceCheckpoint, LimitGroup)
    ]
    for check in checks:
        if await session.scalar(select(check)):
            return True
    return False


async def count_cards_and_deals(session: AsyncSession, owner_id: UUID) -> int:
    cards = await session.scalar(select(func.count()).where(Card.owner_id == owner_id))
    deals = await session.scalar(select(func.count()).where(Deal.owner_id == owner_id))
    return int(cards or 0) + int(deals or 0)


async def delete_domain_data(session: AsyncSession, owner_id: UUID) -> None:
    """Delete the owner's domain rows in FK-safe order (settings are kept and overwritten)."""
    for model in (
        DealAllocation,
        Deal,
        Plan,
        Expense,
        WarmNote,
        BalanceCheckpoint,
        Card,
        LimitGroup,
    ):
        await session.execute(delete(model).where(model.owner_id == owner_id))


async def export_rows(
    session: AsyncSession, owner_id: UUID
) -> tuple[
    list[LimitGroup],
    list[Card],
    list[BalanceCheckpoint],
    list[Deal],
    list[DealAllocation],
    list[Expense],
    list[Plan],
    list[WarmNote],
]:
    def owned(model: Any) -> Any:
        return model.owner_id == owner_id

    return (
        await _all(session, select(LimitGroup).where(owned(LimitGroup)).order_by(LimitGroup.id)),
        await _all(session, select(Card).where(owned(Card)).order_by(Card.created_at, Card.id)),
        await _all(
            session,
            select(BalanceCheckpoint)
            .where(owned(BalanceCheckpoint))
            .order_by(BalanceCheckpoint.as_of, BalanceCheckpoint.id),
        ),
        await _all(session, select(Deal).where(owned(Deal)).order_by(Deal.ts, Deal.id)),
        await _all(
            session,
            select(DealAllocation)
            .where(owned(DealAllocation))
            .order_by(DealAllocation.deal_id, DealAllocation.id),
        ),
        await _all(
            session, select(Expense).where(owned(Expense)).order_by(Expense.date, Expense.id)
        ),
        await _all(session, select(Plan).where(owned(Plan)).order_by(Plan.date, Plan.card_id)),
        await _all(session, select(WarmNote).where(owned(WarmNote)).order_by(WarmNote.date)),
    )


async def _all(session: AsyncSession, statement: Select[Any]) -> list[Any]:
    return list((await session.scalars(statement)).all())
