import logging
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.bootstrap import bootstrap
from app.config import Settings
from app.main import create_app
from app.modules.audit.models import AuditLog
from app.modules.auth.models import RefreshToken
from app.modules.rbac.models import Role, UserRole
from app.modules.users.models import User
from app.security import hash_refresh_token, verify_password


def make_settings(
    database_url: str,
    *,
    email: str | None = None,
    password: str | None = None,
    environment: str = "test",
) -> Settings:
    values: dict[str, object] = {
        "ENV": environment,
        "DATABASE_URL": database_url,
        "JWT_SECRET": "bootstrap-test-secret-with-at-least-32-bytes",
    }
    if email is not None:
        values["SUPERADMIN_EMAIL"] = email
    if password is not None:
        values["SUPERADMIN_PASSWORD"] = password
    if environment == "prod":
        values["DATABASE_URL_DIRECT"] = database_url
    return Settings(**values)


@pytest.mark.asyncio
async def test_bootstrap_creates_idempotent_superadmin_and_restores_role(
    db_session: AsyncSession,
    migrated_database_url: str,
) -> None:
    settings = make_settings(
        migrated_database_url,
        email="Bootstrap-Admin@example.test",
        password="initial-bootstrap-password",
        environment="local",
    )

    user = await bootstrap(db_session, settings)
    assert user is not None
    user_id = user.id
    assert user.email == "bootstrap-admin@example.test"
    assert user.email_verified_at is not None
    assert user.is_active
    assert await verify_password("initial-bootstrap-password", user.password_hash)

    await bootstrap(db_session, settings)
    user_count = await db_session.scalar(
        select(func.count(User.id)).where(User.email == user.email)
    )
    assert user_count == 1

    await db_session.execute(delete(UserRole).where(UserRole.user_id == user_id))
    await db_session.commit()
    await bootstrap(db_session, settings)

    role = await db_session.scalar(select(Role).where(Role.name == "superadmin"))
    assert role is not None
    assignment = await db_session.scalar(
        select(UserRole).where(UserRole.user_id == user_id, UserRole.role_id == role.id)
    )
    assert assignment is not None


@pytest.mark.asyncio
async def test_bootstrap_rotates_password_revokes_sessions_and_audits(
    db_session: AsyncSession,
    migrated_database_url: str,
) -> None:
    email = "rotation-admin@example.test"
    initial = make_settings(
        migrated_database_url,
        email=email,
        password="old-bootstrap-password",
    )
    user = await bootstrap(db_session, initial)
    assert user is not None
    refresh = RefreshToken(
        user_id=user.id,
        family_id=uuid4(),
        token_hash=hash_refresh_token("old-session-refresh-token"),
        expires_at=datetime.now(UTC) + timedelta(days=1),
    )
    db_session.add(refresh)
    await db_session.flush()

    rotated = make_settings(
        migrated_database_url,
        email=email,
        password="new-bootstrap-password",
    )
    await bootstrap(db_session, rotated)
    await db_session.refresh(refresh)
    stored_user = await db_session.scalar(select(User).where(User.email == email))
    audit = await db_session.scalar(
        select(AuditLog).where(
            AuditLog.action == "superadmin.password_rotated",
            AuditLog.target_id == str(user.id),
        )
    )

    assert stored_user is not None
    assert await verify_password("new-bootstrap-password", stored_user.password_hash)
    assert not await verify_password("old-bootstrap-password", stored_user.password_hash)
    assert refresh.revoked_at is not None
    assert audit is not None
    assert audit.actor_user_id == user.id
    assert audit.meta == {}


@pytest.mark.asyncio
async def test_bootstrap_warns_without_credentials_and_production_settings_fail(
    db_session: AsyncSession,
    migrated_database_url: str,
    caplog: pytest.LogCaptureFixture,
) -> None:
    settings = make_settings(migrated_database_url)
    with caplog.at_level(logging.WARNING):
        result = await bootstrap(db_session, settings)

    assert result is None
    assert "Superadmin credentials are unset" in caplog.text
    with pytest.raises(ValidationError):
        make_settings(migrated_database_url, environment="prod")


@pytest.mark.asyncio
async def test_application_lifespan_runs_superadmin_bootstrap(
    migrated_database_url: str,
) -> None:
    settings = make_settings(
        migrated_database_url,
        email="lifespan-admin@example.test",
        password="lifespan-bootstrap-password",
    )
    app = create_app(settings)

    async with app.router.lifespan_context(app):
        async with app.state.session_factory() as session:
            user = await session.scalar(
                select(User).where(User.email == "lifespan-admin@example.test")
            )
            assert user is not None
            assert await verify_password("lifespan-bootstrap-password", user.password_hash)
