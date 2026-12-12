import logging
from datetime import UTC, datetime

from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.modules.audit.service import record
from app.modules.auth.models import RefreshToken
from app.modules.rbac.catalog import seed_rbac
from app.modules.rbac.models import Role, UserRole
from app.modules.settings.repo import get_or_create_settings
from app.modules.users.models import User
from app.security import hash_password, verify_password

logger = logging.getLogger(__name__)


def _normalize_email(email: str) -> str:
    return email.strip().lower()


async def _seed_demo_data(session: AsyncSession, user: User) -> None:
    from app.modules.imports.service import seed_demo_data

    if await seed_demo_data(session, user.id, user.timezone):
        logger.info("Seeded demo dataset for the superadmin")


async def bootstrap(session: AsyncSession, settings: Settings) -> User | None:
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:lock_name, 0))"),
        {"lock_name": "zazor.bootstrap"},
    )
    await seed_rbac(session)

    email = _normalize_email(settings.superadmin_email or "")
    password = (
        settings.superadmin_password.get_secret_value()
        if settings.superadmin_password is not None
        else ""
    )
    if not email or not password:
        if settings.environment == "prod":
            await session.rollback()
            raise RuntimeError("SUPERADMIN_EMAIL and SUPERADMIN_PASSWORD are required in prod")
        logger.warning("Superadmin credentials are unset; skipping superadmin bootstrap")
        await session.commit()
        return None

    user = await session.scalar(select(User).where(User.email == email))
    if user is None:
        # TODO(auth): extend authentication — TOTP 2FA (pyotp) mandatory for superadmin, password reset flow, invite-only onboarding, credential policy hardening
        user = User(
            email=email,
            password_hash=await hash_password(password),
            is_active=True,
            email_verified_at=datetime.now(UTC),
            timezone=settings.default_timezone,
        )
        session.add(user)
        await session.flush()
    elif not await verify_password(password, user.password_hash):
        user.password_hash = await hash_password(password)
        rotated_at = datetime.now(UTC)
        await session.execute(
            update(RefreshToken)
            .where(RefreshToken.user_id == user.id)
            .values(revoked_at=rotated_at)
        )
        record(
            session,
            actor=user.id,
            action="superadmin.password_rotated",
            target_type="user",
            target_id=str(user.id),
        )

    superadmin_role = await session.scalar(select(Role).where(Role.name == "superadmin"))
    if superadmin_role is None:
        raise RuntimeError("RBAC catalog is missing the superadmin role")
    assignment = await session.scalar(
        select(UserRole).where(
            UserRole.user_id == user.id,
            UserRole.role_id == superadmin_role.id,
        )
    )
    if assignment is None:
        session.add(UserRole(user_id=user.id, role_id=superadmin_role.id))

    await get_or_create_settings(session, user.id)
    if settings.seed_demo_data:
        await _seed_demo_data(session, user)
    await session.commit()
    return user
