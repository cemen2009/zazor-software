"""Cross-owner, read-mostly queries. Only the admin module may read across owners (DESIGN §7.3)."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import Date, Select, cast, func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute

from app.modules.audit.models import AuditLog
from app.modules.auth.models import RefreshToken
from app.modules.cards.models import Card, LimitGroup
from app.modules.deals.models import Deal
from app.modules.plans.models import Plan
from app.modules.rbac.models import Role, UserRole
from app.modules.users.models import User
from app.modules.warmup.models import Expense


async def list_users(session: AsyncSession) -> list[tuple[User, int, int]]:
    cards = select(Card.owner_id, func.count(Card.id).label("n")).group_by(Card.owner_id).subquery()
    deals = select(Deal.owner_id, func.count(Deal.id).label("n")).group_by(Deal.owner_id).subquery()
    statement = (
        select(User, func.coalesce(cards.c.n, 0), func.coalesce(deals.c.n, 0))
        .outerjoin(cards, cards.c.owner_id == User.id)
        .outerjoin(deals, deals.c.owner_id == User.id)
        .order_by(User.created_at.desc(), User.id)
    )
    return [(row[0], int(row[1]), int(row[2])) for row in (await session.execute(statement)).all()]


async def roles_by_user(session: AsyncSession, user_ids: list[UUID]) -> dict[UUID, list[str]]:
    result: dict[UUID, list[str]] = {user_id: [] for user_id in user_ids}
    if not user_ids:
        return result
    statement = (
        select(UserRole.user_id, Role.name)
        .join(Role, Role.id == UserRole.role_id)
        .where(UserRole.user_id.in_(user_ids))
        .order_by(Role.name)
    )
    for user_id, name in (await session.execute(statement)).all():
        result[user_id].append(name)
    return result


async def get_user(
    session: AsyncSession, user_id: UUID, *, for_update: bool = False
) -> User | None:
    statement = select(User).where(User.id == user_id)
    if for_update:
        statement = statement.with_for_update()
    return await session.scalar(statement)


async def revoke_all_sessions(session: AsyncSession, user_id: UUID) -> None:
    await session.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )


async def user_counts(session: AsyncSession, user_id: UUID) -> tuple[int, int]:
    cards = await session.scalar(select(func.count(Card.id)).where(Card.owner_id == user_id))
    deals = await session.scalar(select(func.count(Deal.id)).where(Deal.owner_id == user_id))
    return int(cards or 0), int(deals or 0)


async def overview(session: AsyncSession, user_id: UUID) -> dict[str, object]:
    by_status = dict(
        (
            await session.execute(
                select(Card.status, func.count(Card.id))
                .where(Card.owner_id == user_id)
                .group_by(Card.status)
            )
        ).all()
    )
    groups = await session.scalar(
        select(func.count(LimitGroup.id)).where(LimitGroup.owner_id == user_id)
    )
    deal_row = (
        await session.execute(
            select(
                func.count(Deal.id).filter(Deal.status == "active"),
                func.count(Deal.id).filter(Deal.status == "void"),
                func.coalesce(func.sum(Deal.uah_amount).filter(Deal.status == "active"), 0),
                func.min(Deal.ts),
                func.max(Deal.ts),
            ).where(Deal.owner_id == user_id)
        )
    ).one()
    expense_row = (
        await session.execute(
            select(func.count(Expense.id), func.coalesce(func.sum(Expense.amount), 0)).where(
                Expense.owner_id == user_id
            )
        )
    ).one()
    plans = await session.scalar(select(func.count()).where(Plan.owner_id == user_id))
    return {
        "cards_by_status": {str(k): int(v) for k, v in by_status.items()},
        "limit_groups": int(groups or 0),
        "deals_active": int(deal_row[0]),
        "deals_void": int(deal_row[1]),
        "turnover_uah": Decimal(deal_row[2]),
        "first_deal_at": deal_row[3],
        "last_deal_at": deal_row[4],
        "expenses": int(expense_row[0]),
        "expenses_uah": Decimal(expense_row[1]),
        "plans": int(plans or 0),
    }


async def totals(session: AsyncSession) -> dict[str, int]:
    async def count(statement: Select[Any]) -> int:
        return int(await session.scalar(statement) or 0)

    return {
        "users": await count(select(func.count(User.id))),
        "active_users": await count(select(func.count(User.id)).where(User.is_active)),
        "cards": await count(select(func.count(Card.id))),
        "deals": await count(select(func.count(Deal.id))),
        "expenses": await count(select(func.count(Expense.id))),
    }


async def per_day(
    session: AsyncSession,
    column: InstrumentedAttribute[datetime],
    since: datetime,
    timezone_name: str,
) -> dict[date, int]:
    day = cast(func.timezone(timezone_name, column), Date)
    statement = select(day, func.count()).where(column >= since).group_by(day)
    return {row[0]: int(row[1]) for row in (await session.execute(statement)).all()}


async def db_size_bytes(session: AsyncSession) -> int:
    return int(await session.scalar(text("SELECT pg_database_size(current_database())")) or 0)


async def list_audit(
    session: AsyncSession,
    *,
    actor: UUID | None,
    action: str | None,
    from_ts: datetime | None,
    to_ts: datetime | None,
    before_id: int | None,
    limit: int,
) -> list[tuple[AuditLog, str | None]]:
    statement = select(AuditLog, User.email).outerjoin(User, User.id == AuditLog.actor_user_id)
    if actor is not None:
        statement = statement.where(AuditLog.actor_user_id == actor)
    if action:
        statement = statement.where(AuditLog.action.startswith(action, autoescape=True))
    if from_ts is not None:
        statement = statement.where(AuditLog.ts >= from_ts)
    if to_ts is not None:
        statement = statement.where(AuditLog.ts < to_ts)
    if before_id is not None:
        statement = statement.where(AuditLog.id < before_id)
    statement = statement.order_by(AuditLog.id.desc()).limit(limit)
    return [(row[0], row[1]) for row in (await session.execute(statement)).all()]


def window_start(days: int, now: datetime) -> datetime:
    return now - timedelta(days=days)
