from datetime import UTC, datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from app.deps import CurrentUser, RequestContext
from app.domain.money import quantize_uah
from app.errors import BadRequestError, ConflictError, NotFoundError
from app.modules.admin import repo
from app.modules.admin.schemas import (
    AdminMetrics,
    AdminUser,
    AdminUserList,
    AdminUserPatch,
    AuditEntry,
    AuditList,
    DayCount,
    UserOverview,
)
from app.modules.audit.models import AuditLog
from app.modules.audit.service import record
from app.modules.deals.models import Deal
from app.modules.users.models import User

DB_LIMIT_BYTES = 1024**3  # Neon free tier: 1 GB per project.
WINDOW_DAYS = 30


def _admin_user(user: User, roles: list[str], cards: int, deals: int) -> AdminUser:
    return AdminUser(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        is_active=user.is_active,
        roles=roles,
        created_at=user.created_at,
        last_login_at=user.last_login_at,
        cards=cards,
        deals=deals,
    )


async def list_users(session: AsyncSession) -> AdminUserList:
    rows = await repo.list_users(session)
    roles = await repo.roles_by_user(session, [user.id for user, _, _ in rows])
    return AdminUserList(
        items=[_admin_user(user, roles[user.id], cards, deals) for user, cards, deals in rows]
    )


async def _load(session: AsyncSession, user_id: UUID, *, for_update: bool = False) -> User:
    user = await repo.get_user(session, user_id, for_update=for_update)
    if user is None:
        raise NotFoundError("user_not_found", "User not found")
    return user


async def patch_user(
    session: AsyncSession,
    admin: CurrentUser,
    user_id: UUID,
    body: AdminUserPatch,
    context: RequestContext,
) -> AdminUser:
    user = await _load(session, user_id, for_update=True)
    roles = (await repo.roles_by_user(session, [user.id]))[user.id]
    if user.id == admin.id:
        raise ConflictError("cannot_modify_self", "Administrators cannot change their own account")
    if "superadmin" in roles:
        raise ConflictError("cannot_modify_superadmin", "The superadmin cannot be deactivated")
    if user.is_active != body.is_active:
        user.is_active = body.is_active
        if not body.is_active:
            await repo.revoke_all_sessions(session, user.id)
        record(
            session,
            actor=admin.id,
            action="admin.user_activated" if body.is_active else "admin.user_deactivated",
            target_type="user",
            target_id=str(user.id),
            request_context=context,
        )
        await session.commit()
        await session.refresh(user)
    cards, deals = await repo.user_counts(session, user.id)
    return _admin_user(user, roles, cards, deals)


async def user_overview(
    session: AsyncSession,
    admin: CurrentUser,
    user_id: UUID,
    context: RequestContext,
) -> UserOverview:
    user = await _load(session, user_id)
    roles = (await repo.roles_by_user(session, [user.id]))[user.id]
    cards, deals = await repo.user_counts(session, user.id)
    data = await repo.overview(session, user.id)
    record(
        session,
        actor=admin.id,
        action="admin.user_overview_viewed",
        target_type="user",
        target_id=str(user.id),
        request_context=context,
    )
    await session.commit()
    return UserOverview.model_validate(
        {
            **data,
            "user": _admin_user(user, roles, cards, deals),
            "turnover_uah": quantize_uah(data["turnover_uah"]),  # type: ignore[arg-type]
            "expenses_uah": quantize_uah(data["expenses_uah"]),  # type: ignore[arg-type]
        }
    )


async def metrics(session: AsyncSession, admin: CurrentUser) -> AdminMetrics:
    now = datetime.now(UTC)
    tz = ZoneInfo(admin.timezone)
    today = now.astimezone(tz).date()
    first_day = today - timedelta(days=WINDOW_DAYS - 1)
    since = datetime.combine(first_day, datetime.min.time(), tzinfo=tz)
    signups = await repo.per_day(session, User.created_at, since, admin.timezone)
    deals = await repo.per_day(session, Deal.created_at, since, admin.timezone)
    days = [first_day + timedelta(days=i) for i in range(WINDOW_DAYS)]
    totals = await repo.totals(session)
    return AdminMetrics(
        **totals,
        db_size_bytes=await repo.db_size_bytes(session),
        db_limit_bytes=DB_LIMIT_BYTES,
        signups_per_day=[DayCount(date=day, count=signups.get(day, 0)) for day in days],
        deals_per_day=[DayCount(date=day, count=deals.get(day, 0)) for day in days],
    )


def _entry(row: AuditLog, email: str | None) -> AuditEntry:
    return AuditEntry(
        id=row.id,
        ts=row.ts,
        actor_user_id=row.actor_user_id,
        actor_email=email,
        action=row.action,
        target_type=row.target_type,
        target_id=row.target_id,
        ip=str(row.ip) if row.ip is not None else None,
        user_agent=row.user_agent,
        meta=dict(row.meta),
    )


async def list_audit(
    session: AsyncSession,
    *,
    actor: UUID | None,
    action: str | None,
    from_ts: datetime | None,
    to_ts: datetime | None,
    cursor: str | None,
    limit: int,
) -> AuditList:
    before_id: int | None = None
    if cursor is not None:
        if not cursor.isdigit():
            raise BadRequestError("invalid_cursor", "Cursor is invalid")
        before_id = int(cursor)
    rows = await repo.list_audit(
        session,
        actor=actor,
        action=action,
        from_ts=from_ts,
        to_ts=to_ts,
        before_id=before_id,
        limit=limit + 1,
    )
    page = rows[:limit]
    return AuditList(
        items=[_entry(row, email) for row, email in page],
        next_cursor=str(page[-1][0].id) if len(rows) > limit and page else None,
    )
