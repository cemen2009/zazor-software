from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import Date, case, cast, func, literal, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.stats import DirectionStats
from app.modules.deals.models import Deal, DealAllocation
from app.modules.warmup.models import Expense

ZERO = Decimal("0")


def _dec(value: object) -> Decimal:
    if value is None:
        return ZERO
    return value if isinstance(value, Decimal) else Decimal(str(value))


async def direction_totals(
    session: AsyncSession,
    owner_id: UUID,
    start: datetime | None,
    end: datetime | None,
    *,
    timezone_name: str | None = None,
) -> dict[tuple[date | None, str], DirectionStats]:
    """Per-direction sums of active deals in ``[start, end)``; per local day if a tz is given."""
    fees = (
        select(DealAllocation.deal_id, func.sum(DealAllocation.fee).label("fee"))
        .where(DealAllocation.owner_id == owner_id)
        .group_by(DealAllocation.deal_id)
        .subquery("fees")
    )
    bank_fee = func.coalesce(fees.c.fee, literal(ZERO))
    day = (
        cast(func.timezone(timezone_name, Deal.ts), Date)
        if timezone_name is not None
        else literal(None, Date)
    )
    statement = (
        select(
            day,
            Deal.direction,
            func.count(Deal.id),
            func.sum(Deal.uah_amount),
            func.sum(Deal.uah_amount / Deal.price),
            func.sum(Deal.ex_fee_usdt),
            func.sum(case((Deal.settlement == "cards", bank_fee), else_=literal(ZERO))),
        )
        .outerjoin(fees, fees.c.deal_id == Deal.id)
        .where(Deal.owner_id == owner_id, Deal.status == "active")
        .group_by(day, Deal.direction)
    )
    if start is not None:
        statement = statement.where(Deal.ts >= start)
    if end is not None:
        statement = statement.where(Deal.ts < end)
    result: dict[tuple[date | None, str], DirectionStats] = {}
    for row in (await session.execute(statement)).all():
        result[(row[0], row[1])] = DirectionStats(
            qty_usdt=_dec(row[4]),
            uah=_dec(row[3]),
            ex_fees_usdt=_dec(row[5]),
            bank_fees_uah=_dec(row[6]),
            count=int(row[2]),
        )
    return result


async def expense_totals(
    session: AsyncSession,
    owner_id: UUID,
    date_from: date | None,
    date_to: date | None,
) -> dict[date, Decimal]:
    statement = (
        select(Expense.date, func.sum(Expense.amount))
        .where(Expense.owner_id == owner_id)
        .group_by(Expense.date)
    )
    if date_from is not None:
        statement = statement.where(Expense.date >= date_from)
    if date_to is not None:
        statement = statement.where(Expense.date < date_to)
    return {row[0]: _dec(row[1]) for row in (await session.execute(statement)).all()}
