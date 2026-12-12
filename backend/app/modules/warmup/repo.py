from datetime import date
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.cards.models import Card
from app.modules.plans.models import WarmNote
from app.modules.warmup.models import Expense


async def list_expenses(
    session: AsyncSession,
    owner_id: UUID,
    date_from: date | None,
    date_to: date | None,
) -> list[Expense]:
    statement = select(Expense).where(Expense.owner_id == owner_id)
    if date_from is not None:
        statement = statement.where(Expense.date >= date_from)
    if date_to is not None:
        statement = statement.where(Expense.date < date_to)
    statement = statement.order_by(Expense.date, Expense.created_at, Expense.id)
    return list((await session.scalars(statement)).all())


async def list_notes(
    session: AsyncSession,
    owner_id: UUID,
    date_from: date | None,
    date_to: date | None,
) -> list[WarmNote]:
    statement = select(WarmNote).where(WarmNote.owner_id == owner_id)
    if date_from is not None:
        statement = statement.where(WarmNote.date >= date_from)
    if date_to is not None:
        statement = statement.where(WarmNote.date < date_to)
    return list((await session.scalars(statement.order_by(WarmNote.date))).all())


async def get_expense(session: AsyncSession, owner_id: UUID, expense_id: UUID) -> Expense | None:
    return await session.scalar(
        select(Expense).where(Expense.owner_id == owner_id, Expense.id == expense_id)
    )


async def cell_expenses(
    session: AsyncSession,
    owner_id: UUID,
    day: date,
    bank: str,
) -> list[Expense]:
    statement = (
        select(Expense)
        .where(Expense.owner_id == owner_id, Expense.date == day, Expense.bank == bank)
        .order_by(Expense.created_at, Expense.id)
        .with_for_update()
    )
    return list((await session.scalars(statement)).all())


async def owner_cards(session: AsyncSession, owner_id: UUID) -> list[Card]:
    statement = select(Card).where(Card.owner_id == owner_id).order_by(Card.created_at, Card.id)
    return list((await session.scalars(statement)).all())


async def delete_expenses(session: AsyncSession, owner_id: UUID, ids: list[UUID]) -> None:
    if ids:
        await session.execute(
            delete(Expense).where(Expense.owner_id == owner_id, Expense.id.in_(ids))
        )


async def get_note(session: AsyncSession, owner_id: UUID, day: date) -> WarmNote | None:
    return await session.get(WarmNote, (owner_id, day))
