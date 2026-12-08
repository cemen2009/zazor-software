from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.auth.models import RefreshToken
from app.modules.rbac.models import Permission, Role, RolePermission, UserRole
from app.modules.users.models import User


@dataclass(frozen=True)
class UserAccess:
    user: User
    roles: tuple[str, ...]
    permissions: tuple[str, ...]


async def get_user_by_email(session: AsyncSession, email: str) -> User | None:
    return await session.scalar(select(User).where(User.email == email))


async def insert_user(session: AsyncSession, user: User) -> None:
    session.add(user)
    await session.flush()


async def get_user_by_id(session: AsyncSession, user_id: UUID) -> User | None:
    return await session.get(User, user_id)


async def get_user_access(session: AsyncSession, user_id: UUID) -> UserAccess | None:
    statement = (
        select(User, Role.name, Permission.code)
        .outerjoin(UserRole, UserRole.user_id == User.id)
        .outerjoin(Role, Role.id == UserRole.role_id)
        .outerjoin(RolePermission, RolePermission.role_id == Role.id)
        .outerjoin(Permission, Permission.id == RolePermission.permission_id)
        .where(User.id == user_id)
    )
    rows = (await session.execute(statement)).all()
    if not rows:
        return None
    roles = {role_name for _, role_name, _ in rows if role_name is not None}
    permissions = {code for _, _, code in rows if code is not None}
    return UserAccess(rows[0][0], tuple(sorted(roles)), tuple(sorted(permissions)))


async def get_role(session: AsyncSession, role_name: str) -> Role | None:
    return await session.scalar(select(Role).where(Role.name == role_name))


async def assign_role(session: AsyncSession, user_id: UUID, role_id: UUID) -> None:
    session.add(UserRole(user_id=user_id, role_id=role_id))
    await session.flush()


async def insert_refresh_token(session: AsyncSession, token: RefreshToken) -> None:
    session.add(token)
    await session.flush()


async def get_refresh_token(
    session: AsyncSession,
    token_hash: str,
    *,
    for_update: bool = False,
) -> RefreshToken | None:
    statement = select(RefreshToken).where(RefreshToken.token_hash == token_hash)
    if for_update:
        statement = statement.with_for_update()
    return await session.scalar(statement)


async def revoke_token_family(
    session: AsyncSession,
    family_id: UUID,
    revoked_at: datetime,
) -> None:
    await session.execute(
        update(RefreshToken)
        .where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=revoked_at)
    )


async def revoke_other_sessions(
    session: AsyncSession,
    user_id: UUID,
    current_family_id: UUID | None,
    revoked_at: datetime,
) -> None:
    statement = update(RefreshToken).where(
        RefreshToken.user_id == user_id,
        RefreshToken.revoked_at.is_(None),
    )
    if current_family_id is not None:
        statement = statement.where(RefreshToken.family_id != current_family_id)
    await session.execute(statement.values(revoked_at=revoked_at))
