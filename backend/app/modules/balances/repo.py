"""Balance aggregation queries (DESIGN §8.6). All functions are owner-scoped."""

from collections.abc import Iterable
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import case, func, literal, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql import Subquery

from app.modules.cards.models import BalanceCheckpoint, Card
from app.modules.deals.models import Deal, DealAllocation
from app.modules.warmup.models import Expense

ZERO = Decimal("0")
EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


def _latest_card_checkpoints(owner_id: UUID) -> Subquery:
    return (
        select(
            BalanceCheckpoint.card_id.label("card_id"),
            BalanceCheckpoint.amount.label("amount"),
            BalanceCheckpoint.as_of.label("as_of"),
        )
        .where(
            BalanceCheckpoint.owner_id == owner_id,
            BalanceCheckpoint.subject_type == "card",
        )
        .ext(distinct_on(BalanceCheckpoint.card_id))
        .order_by(
            BalanceCheckpoint.card_id,
            BalanceCheckpoint.as_of.desc(),
            BalanceCheckpoint.created_at.desc(),
        )
        .subquery("latest")
    )


async def card_balances(
    session: AsyncSession,
    owner_id: UUID,
    card_ids: Iterable[UUID] | None = None,
) -> dict[UUID, Decimal]:
    """Latest checkpoint + deal flows posted after it − expenses posted after it."""
    latest = _latest_card_checkpoints(owner_id)
    anchor = (
        select(
            Card.id.label("card_id"),
            func.coalesce(latest.c.amount, literal(ZERO)).label("base"),
            func.coalesce(latest.c.as_of, Card.created_at).label("as_of"),
        )
        .select_from(Card)
        .outerjoin(latest, latest.c.card_id == Card.id)
        .where(Card.owner_id == owner_id)
    )
    ids = None if card_ids is None else set(card_ids)
    if ids is not None:
        if not ids:
            return {}
        anchor = anchor.where(Card.id.in_(ids))
    anchor_cte = anchor.cte("anchor")

    flow = case(
        (Deal.direction == "sell", DealAllocation.amount - DealAllocation.fee),
        else_=-(DealAllocation.amount + DealAllocation.fee),
    )
    flows = (
        select(DealAllocation.card_id.label("card_id"), func.sum(flow).label("total"))
        .join(Deal, Deal.id == DealAllocation.deal_id)
        .join(anchor_cte, anchor_cte.c.card_id == DealAllocation.card_id)
        .where(
            DealAllocation.owner_id == owner_id,
            Deal.owner_id == owner_id,
            Deal.status == "active",
            Deal.settlement == "cards",
            Deal.posted_at > anchor_cte.c.as_of,
        )
        .group_by(DealAllocation.card_id)
        .subquery("flows")
    )
    spent = (
        select(Expense.card_id.label("card_id"), func.sum(Expense.amount).label("total"))
        .join(anchor_cte, anchor_cte.c.card_id == Expense.card_id)
        .where(Expense.owner_id == owner_id, Expense.posted_at > anchor_cte.c.as_of)
        .group_by(Expense.card_id)
        .subquery("spent")
    )
    statement = (
        select(
            anchor_cte.c.card_id,
            anchor_cte.c.base,
            func.coalesce(flows.c.total, literal(ZERO)),
            func.coalesce(spent.c.total, literal(ZERO)),
        )
        .select_from(anchor_cte)
        .outerjoin(flows, flows.c.card_id == anchor_cte.c.card_id)
        .outerjoin(spent, spent.c.card_id == anchor_cte.c.card_id)
    )
    rows = (await session.execute(statement)).all()
    return {row[0]: Decimal(row[1]) + Decimal(row[2]) - Decimal(row[3]) for row in rows}


async def exchange_balances(session: AsyncSession, owner_id: UUID) -> dict[str, Decimal]:
    """USDT per platform: latest platform checkpoint + net USDT of deals posted after it."""
    latest = (
        select(
            BalanceCheckpoint.platform.label("platform"),
            BalanceCheckpoint.amount.label("amount"),
            BalanceCheckpoint.as_of.label("as_of"),
        )
        .where(
            BalanceCheckpoint.owner_id == owner_id,
            BalanceCheckpoint.subject_type == "exchange",
        )
        .ext(distinct_on(BalanceCheckpoint.platform))
        .order_by(
            BalanceCheckpoint.platform,
            BalanceCheckpoint.as_of.desc(),
            BalanceCheckpoint.created_at.desc(),
        )
        .subquery("latest")
    )
    qty = Deal.uah_amount / Deal.price
    signed_net = case(
        (Deal.direction == "sell", -(qty + Deal.ex_fee_usdt)),
        else_=qty - Deal.ex_fee_usdt,
    )
    deal_rows = (
        await session.execute(
            select(Deal.platform, func.sum(signed_net))
            .outerjoin(latest, latest.c.platform == Deal.platform)
            .where(
                Deal.owner_id == owner_id,
                Deal.status == "active",
                Deal.posted_at > func.coalesce(latest.c.as_of, literal(EPOCH)),
            )
            .group_by(Deal.platform)
        )
    ).all()
    checkpoint_rows = (await session.execute(select(latest.c.platform, latest.c.amount))).all()
    result: dict[str, Decimal] = {str(row[0]): Decimal(row[1]) for row in checkpoint_rows}
    for platform, total in deal_rows:
        result[str(platform)] = result.get(str(platform), ZERO) + Decimal(total or 0)
    return result


async def add_exchange_checkpoint(
    session: AsyncSession,
    owner_id: UUID,
    platform: str,
    amount: Decimal,
) -> BalanceCheckpoint:
    checkpoint = BalanceCheckpoint(
        owner_id=owner_id,
        subject_type="exchange",
        platform=platform,
        amount=amount,
        as_of=datetime.now(UTC),
    )
    session.add(checkpoint)
    await session.flush()
    return checkpoint


async def list_cards(session: AsyncSession, owner_id: UUID) -> list[Card]:
    statement = select(Card).where(Card.owner_id == owner_id).order_by(Card.created_at, Card.id)
    return list((await session.scalars(statement)).all())
