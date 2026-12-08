import json
from uuid import UUID

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select

from app.config import Settings
from app.main import create_app
from app.modules.audit.models import AuditLog
from app.modules.users.models import User


def set_refresh_cookie(client: httpx.AsyncClient, token: str) -> None:
    client.cookies.set("zazor_rt", token, domain="test.local", path="/api/v1/auth")


@pytest.mark.asyncio
async def test_register_sets_refresh_cookie_and_me(api_client: httpx.AsyncClient) -> None:
    response = await api_client.post(
        "/api/v1/auth/register",
        json={
            "email": "  Member@Example.test ",
            "password": "correct horse battery staple",
            "displayName": "Test Member",
        },
    )

    assert response.status_code == 201
    body = response.json()
    assert body["user"]["email"] == "member@example.test"
    assert body["user"]["roles"] == ["user"]
    assert "admin:users:read" not in body["user"]["permissions"]
    assert "refreshToken" not in body
    cookie = response.headers["set-cookie"]
    assert "zazor_rt=" in cookie
    assert "HttpOnly" in cookie
    assert "SameSite=strict" in cookie
    assert "Path=/api/v1/auth" in cookie
    assert "Secure" not in cookie

    me_response = await api_client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {body['accessToken']}"},
    )
    assert me_response.status_code == 200
    assert me_response.json()["displayName"] == "Test Member"


@pytest.mark.asyncio
async def test_registration_rejects_duplicate_and_reserved_email(
    api_client: httpx.AsyncClient,
) -> None:
    payload = {"email": "new@example.test", "password": "a-long-password"}
    assert (await api_client.post("/api/v1/auth/register", json=payload)).status_code == 201
    duplicate = await api_client.post("/api/v1/auth/register", json=payload)
    reserved = await api_client.post(
        "/api/v1/auth/register",
        json={"email": "RESERVED@example.test", "password": "a-long-password"},
    )

    assert duplicate.status_code == reserved.status_code == 409
    assert duplicate.json()["code"] == reserved.json()["code"] == "email_exists"


@pytest.mark.asyncio
async def test_registration_gate_and_password_email_policy(
    api_app: FastAPI,
    api_client: httpx.AsyncClient,
) -> None:
    api_app.state.settings.registration_enabled = False
    disabled = await api_client.post(
        "/api/v1/auth/register",
        json={"email": "disabled@example.test", "password": "a-long-password"},
    )
    api_app.state.settings.registration_enabled = True
    same_email_password = await api_client.post(
        "/api/v1/auth/register",
        json={"email": "same@example.test", "password": "same@example.test"},
    )

    assert disabled.status_code == 403
    assert same_email_password.status_code == 400


@pytest.mark.asyncio
async def test_login_failures_are_generic_and_success_returns_access_token(
    api_client: httpx.AsyncClient,
) -> None:
    payload = {"email": "login@example.test", "password": "a-long-password"}
    await api_client.post("/api/v1/auth/register", json=payload)
    wrong_password = await api_client.post(
        "/api/v1/auth/login",
        json={"email": payload["email"], "password": "wrong-password"},
    )
    unknown_email = await api_client.post(
        "/api/v1/auth/login",
        json={"email": "unknown@example.test", "password": "wrong-password"},
    )
    success = await api_client.post("/api/v1/auth/login", json=payload)

    assert wrong_password.status_code == unknown_email.status_code == 401
    assert wrong_password.json() == unknown_email.json()
    assert success.status_code == 200
    assert success.json()["accessToken"]
    assert "zazor_rt=" in success.headers["set-cookie"]


@pytest.mark.asyncio
async def test_refresh_rotates_and_reuse_revokes_the_family(
    api_client: httpx.AsyncClient,
) -> None:
    registered = await api_client.post(
        "/api/v1/auth/register",
        json={"email": "refresh@example.test", "password": "a-long-password"},
    )
    old_refresh = api_client.cookies.get("zazor_rt")
    rotated = await api_client.post("/api/v1/auth/refresh")
    new_refresh = api_client.cookies.get("zazor_rt")
    assert old_refresh is not None
    assert new_refresh is not None
    set_refresh_cookie(api_client, old_refresh)
    replay = await api_client.post("/api/v1/auth/refresh")
    api_client.cookies.set("zazor_rt", new_refresh)
    family_reuse = await api_client.post("/api/v1/auth/refresh")

    assert registered.status_code == 201
    assert rotated.status_code == 200
    assert old_refresh != new_refresh
    assert replay.status_code == family_reuse.status_code == 401


@pytest.mark.asyncio
async def test_logout_is_idempotent_and_clears_refresh_cookie(
    api_client: httpx.AsyncClient,
) -> None:
    await api_client.post(
        "/api/v1/auth/register",
        json={"email": "logout@example.test", "password": "a-long-password"},
    )
    first_logout = await api_client.post("/api/v1/auth/logout")
    second_logout = await api_client.post("/api/v1/auth/logout")

    assert first_logout.status_code == second_logout.status_code == 204
    assert "Max-Age=0" in first_logout.headers["set-cookie"]


@pytest.mark.asyncio
async def test_change_password_revokes_other_sessions_and_keeps_current_family(
    api_client: httpx.AsyncClient,
) -> None:
    payload = {"email": "change@example.test", "password": "a-long-password"}
    registered = await api_client.post("/api/v1/auth/register", json=payload)
    first_refresh = api_client.cookies.get("zazor_rt")
    access_token = registered.json()["accessToken"]
    await api_client.post("/api/v1/auth/login", json=payload)
    current_refresh = api_client.cookies.get("zazor_rt")
    assert first_refresh is not None
    assert current_refresh is not None
    changed = await api_client.post(
        "/api/v1/auth/change-password",
        headers={"Authorization": f"Bearer {access_token}"},
        json={"currentPassword": payload["password"], "newPassword": "new-long-password"},
    )
    set_refresh_cookie(api_client, first_refresh)
    revoked = await api_client.post("/api/v1/auth/refresh")
    set_refresh_cookie(api_client, current_refresh)
    current = await api_client.post("/api/v1/auth/refresh")
    old_login = await api_client.post("/api/v1/auth/login", json=payload)
    new_login = await api_client.post(
        "/api/v1/auth/login",
        json={"email": payload["email"], "password": "new-long-password"},
    )

    assert changed.status_code == 204
    assert revoked.status_code == 401
    assert current.status_code == 200
    assert old_login.status_code == 401
    assert new_login.status_code == 200


@pytest.mark.asyncio
async def test_inactive_user_cannot_login_refresh_or_use_access_token(
    api_app: FastAPI,
    api_client: httpx.AsyncClient,
) -> None:
    payload = {"email": "inactive@example.test", "password": "a-long-password"}
    registered = await api_client.post("/api/v1/auth/register", json=payload)
    access_token = registered.json()["accessToken"]
    async with api_app.state.session_factory() as session:
        user = await session.scalar(select(User).where(User.email == payload["email"]))
        assert user is not None
        user.is_active = False
        await session.commit()

    login = await api_client.post("/api/v1/auth/login", json=payload)
    me_response = await api_client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {access_token}"},
    )
    refresh = await api_client.post("/api/v1/auth/refresh")

    assert login.status_code == me_response.status_code == refresh.status_code == 401


@pytest.mark.asyncio
async def test_refresh_cookie_is_secure_in_production(
    api_client: httpx.AsyncClient,
    migrated_database_url: str,
) -> None:
    payload = {"email": "secure-cookie@example.test", "password": "a-long-password"}
    await api_client.post("/api/v1/auth/register", json=payload)
    settings = Settings(
        ENV="prod",
        DATABASE_URL=migrated_database_url,
        DATABASE_URL_DIRECT=migrated_database_url,
        JWT_SECRET="test-secret-with-at-least-32-bytes",
        SUPERADMIN_EMAIL="reserved@example.test",
        SUPERADMIN_PASSWORD="a-long-superadmin-password",
    )
    app = create_app(settings)
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
        ) as prod_client:
            login = await prod_client.post("/api/v1/auth/login", json=payload)
        assert login.status_code == 200
        assert "Secure" in login.headers["set-cookie"]
    finally:
        await app.state.db_engine.dispose()


@pytest.mark.asyncio
async def test_auth_events_include_request_context_and_redact_credentials(
    api_app: FastAPI,
    api_client: httpx.AsyncClient,
) -> None:
    email = "audit-events@example.test"
    password = "initial-audit-password"
    new_password = "replacement-audit-password"
    registration = await api_client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password},
    )
    user_id = UUID(registration.json()["user"]["id"])
    register_access_token = registration.json()["accessToken"]
    register_refresh_token = api_client.cookies.get("zazor_rt")
    login = await api_client.post("/api/v1/auth/login", json={"email": email, "password": password})
    login_access_token = login.json()["accessToken"]
    login_refresh_token = api_client.cookies.get("zazor_rt")
    await api_client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "wrong-audit-password"},
    )
    rotated = await api_client.post("/api/v1/auth/refresh")
    rotated_refresh_token = api_client.cookies.get("zazor_rt")
    assert login_refresh_token is not None
    assert rotated_refresh_token is not None
    set_refresh_cookie(api_client, login_refresh_token)
    await api_client.post("/api/v1/auth/refresh")
    fresh_login = await api_client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
    )
    fresh_access_token = fresh_login.json()["accessToken"]
    fresh_refresh_token = api_client.cookies.get("zazor_rt")
    changed = await api_client.post(
        "/api/v1/auth/change-password",
        headers={"Authorization": f"Bearer {fresh_access_token}"},
        json={"currentPassword": password, "newPassword": new_password},
    )
    logged_out = await api_client.post("/api/v1/auth/logout")
    assert rotated.status_code == 200
    assert changed.status_code == 204
    assert logged_out.status_code == 204

    async with api_app.state.session_factory() as session:
        audit_rows = list(
            (
                await session.scalars(
                    select(AuditLog).where(AuditLog.actor_user_id == user_id).order_by(AuditLog.ts)
                )
            ).all()
        )

    actions = {row.action for row in audit_rows}
    assert {
        "auth.register",
        "auth.login.success",
        "auth.login.failure",
        "auth.refresh_reuse_detected",
        "auth.password_changed",
        "auth.logout",
    }.issubset(actions)
    failed_login = next(row for row in audit_rows if row.action == "auth.login.failure")
    assert failed_login.ip is not None
    assert failed_login.user_agent is not None
    assert "emailHash" in failed_login.meta

    serialized_metadata = json.dumps([row.meta for row in audit_rows])
    secret_values = [
        email,
        password,
        new_password,
        "wrong-audit-password",
        register_access_token,
        login_access_token,
        fresh_access_token,
    ]
    secret_values.extend(
        token
        for token in (
            register_refresh_token,
            login_refresh_token,
            rotated_refresh_token,
            fresh_refresh_token,
        )
        if token is not None
    )
    assert all(secret not in serialized_metadata for secret in secret_values)
