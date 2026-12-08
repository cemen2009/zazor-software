from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.deps import RequestContext
from app.modules.audit.models import AuditLog
from app.modules.audit.service import record
from app.modules.cards.models import BalanceCheckpoint
from app.modules.deals.models import Deal
from app.modules.rbac.catalog import ADMIN_PERMISSIONS, ROLE_PERMISSIONS, seed_rbac
from app.modules.rbac.models import Permission, Role, RolePermission
from app.modules.users.models import User


@pytest.mark.asyncio
async def test_migrated_postgres_is_queryable(db_session: AsyncSession) -> None:
    result = await db_session.execute(text("SELECT 1"))
    assert result.scalar_one() == 1


@pytest.mark.asyncio
async def test_readyz_checks_postgres(api_client: httpx.AsyncClient) -> None:
    response = await api_client.get("/readyz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


@pytest.mark.asyncio
async def test_rbac_seed_is_idempotent_and_assigns_expected_permissions(
    db_session: AsyncSession,
) -> None:
    await seed_rbac(db_session)
    await seed_rbac(db_session)

    roles = {role.name: role for role in (await db_session.scalars(select(Role))).all()}
    assert set(roles) == set(ROLE_PERMISSIONS)
    result = await db_session.execute(
        select(Role.name, Permission.code)
        .join(RolePermission, RolePermission.role_id == Role.id)
        .join(Permission, Permission.id == RolePermission.permission_id)
    )
    permissions_by_role: dict[str, set[str]] = {}
    for role_name, permission_code in result.all():
        permissions_by_role.setdefault(role_name, set()).add(permission_code)

    assert permissions_by_role["user"] == set(ROLE_PERMISSIONS["user"])
    assert not permissions_by_role["user"].intersection(ADMIN_PERMISSIONS)
    assert permissions_by_role["superadmin"] == set(ROLE_PERMISSIONS["superadmin"])
    assert len((await db_session.scalars(select(Permission))).all()) == len(
        set(ROLE_PERMISSIONS["superadmin"])
    )


@pytest.mark.asyncio
async def test_user_email_uniqueness_is_case_insensitive(db_session: AsyncSession) -> None:
    db_session.add(User(email="CaseSensitive@example.test", password_hash="hash"))
    await db_session.flush()
    db_session.add(User(email="casesensitive@example.test", password_hash="hash"))

    with pytest.raises(IntegrityError):
        await db_session.flush()

    await db_session.rollback()


@pytest.mark.asyncio
async def test_audit_record_rolls_back_with_the_callers_transaction(
    db_session: AsyncSession,
) -> None:
    record(
        db_session,
        actor=None,
        action="test.rollback",
        meta={"safe": "value"},
        request_context=RequestContext(ip=None, user_agent="audit-test"),
    )
    await db_session.flush()
    assert await db_session.scalar(select(AuditLog.id).where(AuditLog.action == "test.rollback"))

    await db_session.rollback()

    assert (
        await db_session.scalar(select(AuditLog.id).where(AuditLog.action == "test.rollback"))
        is None
    )


async def _new_user(session: AsyncSession) -> User:
    user = User(
        email=f"schema-{uuid4().hex}@example.test",
        password_hash="test-hash",
    )
    session.add(user)
    await session.flush()
    return user


def _deal(owner_id: object, idempotency_key: str, *, uah_amount: Decimal = Decimal("1")) -> Deal:
    return Deal(
        owner_id=owner_id,
        ts=datetime.now(UTC),
        platform="Binance",
        direction="sell",
        uah_amount=uah_amount,
        price=Decimal("1"),
        ex_fee_mode="none",
        settlement="transit",
        idempotency_key=idempotency_key,
    )


@pytest.mark.asyncio
async def test_domain_constraints_reject_negative_deal_amount(
    db_session: AsyncSession,
) -> None:
    user = await _new_user(db_session)
    db_session.add(_deal(user.id, "negative", uah_amount=Decimal("-1")))

    with pytest.raises(IntegrityError):
        await db_session.flush()

    await db_session.rollback()


@pytest.mark.asyncio
async def test_checkpoint_requires_matching_single_subject(
    db_session: AsyncSession,
) -> None:
    user = await _new_user(db_session)
    db_session.add(
        BalanceCheckpoint(
            owner_id=user.id,
            subject_type="card",
            card_id=None,
            platform="Binance",
            amount=Decimal("10"),
        )
    )

    with pytest.raises(IntegrityError):
        await db_session.flush()

    await db_session.rollback()


@pytest.mark.asyncio
async def test_idempotency_key_is_unique_per_owner_only(db_session: AsyncSession) -> None:
    user_a = await _new_user(db_session)
    user_b = await _new_user(db_session)
    db_session.add_all([_deal(user_a.id, "shared-key"), _deal(user_b.id, "shared-key")])
    await db_session.flush()

    db_session.add(_deal(user_a.id, "shared-key"))
    with pytest.raises(IntegrityError):
        await db_session.flush()

    await db_session.rollback()
