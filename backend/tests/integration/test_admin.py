"""T3.1 — admin API invariants, audit and aggregates-only overview."""

from uuid import UUID

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import delete, select

from app.modules.rbac.models import Role, UserRole
from tests.helpers import PASSWORD, Api


async def make_superadmin(api_app: FastAPI, api: Api) -> None:
    async with api_app.state.session_factory() as session:
        role = await session.scalar(select(Role).where(Role.name == "superadmin"))
        assert role is not None
        await session.execute(delete(UserRole).where(UserRole.user_id == UUID(api.user_id)))
        session.add(UserRole(user_id=UUID(api.user_id), role_id=role.id))
        await session.commit()


@pytest.mark.asyncio
async def test_deactivate_revokes_sessions_and_blocks_login(
    api_client: httpx.AsyncClient, api_app: FastAPI
) -> None:
    admin = await Api.register(api_client, "admin-main")
    await make_superadmin(api_app, admin)
    victim = await Api.register(api_client, "admin-victim")
    await victim.create_card()

    users = (await admin.get("/api/v1/admin/users")).json()["items"]
    row = next(u for u in users if u["id"] == victim.user_id)
    assert row["cards"] == 1 and row["roles"] == ["user"] and row["isActive"] is True

    off = await admin.send("PATCH", f"/api/v1/admin/users/{victim.user_id}", {"isActive": False})
    assert off.status_code == 200 and off.json()["isActive"] is False
    assert (await victim.get("/api/v1/cards")).status_code == 401
    assert (await api_client.post("/api/v1/auth/refresh")).status_code == 401
    email = row["email"]
    login = await api_client.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
    assert login.status_code == 401

    on = await admin.send("PATCH", f"/api/v1/admin/users/{victim.user_id}", {"isActive": True})
    assert on.json()["isActive"] is True
    login = await api_client.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
    assert login.status_code == 200

    audit = (await admin.get("/api/v1/admin/audit", action="admin.user_")).json()["items"]
    assert [a["action"] for a in audit[:2]] == ["admin.user_activated", "admin.user_deactivated"]
    assert audit[0]["targetId"] == victim.user_id


@pytest.mark.asyncio
async def test_cannot_deactivate_self_or_superadmin(
    api_client: httpx.AsyncClient, api_app: FastAPI
) -> None:
    admin = await Api.register(api_client, "admin-self")
    other_admin = await Api.register(api_client, "admin-other")
    await make_superadmin(api_app, admin)
    await make_superadmin(api_app, other_admin)
    myself = await admin.send("PATCH", f"/api/v1/admin/users/{admin.user_id}", {"isActive": False})
    assert myself.status_code == 409 and myself.json()["code"] == "cannot_modify_self"
    other = await admin.send(
        "PATCH", f"/api/v1/admin/users/{other_admin.user_id}", {"isActive": False}
    )
    assert other.status_code == 409 and other.json()["code"] == "cannot_modify_superadmin"
    missing = await admin.send(
        "PATCH", "/api/v1/admin/users/00000000-0000-0000-0000-000000000001", {"isActive": False}
    )
    assert missing.status_code == 404
    # No endpoint can change roles: unknown fields are rejected.
    roles = await admin.send(
        "PATCH", f"/api/v1/admin/users/{other_admin.user_id}", {"isActive": True, "roles": []}
    )
    assert roles.status_code == 422


@pytest.mark.asyncio
async def test_overview_is_aggregates_only_and_audited(
    api_client: httpx.AsyncClient, api_app: FastAPI
) -> None:
    admin = await Api.register(api_client, "admin-overview")
    await make_superadmin(api_app, admin)
    user = await Api.register(api_client, "admin-overview-user")
    card = await user.create_card(last4="9876", notes="secret note", nickname="Black")
    await user.create_deal(allocations=[(card["id"], "1500.00")], memo="private memo")
    await user.create_deal(uahAmount="250.00")

    response = await admin.get(f"/api/v1/admin/users/{user.user_id}/overview")
    assert response.status_code == 200
    body = response.json()
    assert body["dealsActive"] == 2 and body["turnoverUah"] == "1750.00"
    assert body["cardsByStatus"] == {"active": 1}
    text = response.text
    for secret in ("9876", "secret note", "private memo", "Black", card["id"]):
        assert secret not in text
    audit = (await admin.get("/api/v1/admin/audit", action="admin.user_overview_viewed")).json()
    assert audit["items"][0]["targetId"] == user.user_id
    assert audit["items"][0]["actorUserId"] == admin.user_id


@pytest.mark.asyncio
async def test_metrics_and_audit_pagination(
    api_client: httpx.AsyncClient, api_app: FastAPI
) -> None:
    admin = await Api.register(api_client, "admin-metrics")
    await make_superadmin(api_app, admin)
    await admin.create_deal()
    metrics = (await admin.get("/api/v1/admin/metrics")).json()
    assert metrics["dbSizeBytes"] > 0 and metrics["dbLimitBytes"] == 1024**3
    assert len(metrics["signupsPerDay"]) == 30 and metrics["signupsPerDay"][-1]["count"] >= 1
    assert metrics["dealsPerDay"][-1]["count"] >= 1
    assert metrics["users"] >= metrics["activeUsers"] >= 1

    first = (await admin.get("/api/v1/admin/audit", limit=2)).json()
    assert len(first["items"]) == 2 and first["nextCursor"]
    second = (await admin.get("/api/v1/admin/audit", limit=2, cursor=first["nextCursor"])).json()
    assert second["items"][0]["id"] < first["items"][-1]["id"]
    mine = (await admin.get("/api/v1/admin/audit", actor=admin.user_id)).json()["items"]
    assert mine and all(a["actorUserId"] == admin.user_id for a in mine)
    assert all("password" not in str(a["meta"]).lower() for a in mine)
