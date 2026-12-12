from collections.abc import Mapping
from dataclasses import dataclass
from uuid import UUID, uuid4

import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI
from sqlalchemy import delete, select

from app.deps import CurrentUser, require
from app.errors import ForbiddenError
from app.modules.rbac.models import Role, UserRole
from app.modules.users.models import User

ACTORS = ("anonymous", "user_A", "user_B", "superadmin")
# Routes acting on the caller's own data only: anonymous is rejected, everyone else succeeds.
OWNED_COLLECTION = {"anonymous": 401, "user_A": 200, "user_B": 200, "superadmin": 200}
# user_A mutates their own object (204); everyone else gets 404 (no existence leak).
# Admin routes: anonymous 401, regular users 403, only the superadmin succeeds.
ADMIN_ONLY = {"anonymous": 401, "user_A": 403, "user_B": 403, "superadmin": 200}
OWNED_OBJECT_NO_CONTENT = {"anonymous": 401, "user_A": 204, "user_B": 404, "superadmin": 404}
MATRIX: dict[tuple[str, str], dict[str, int]] = {
    ("GET", "/healthz"): {actor: 200 for actor in ACTORS},
    ("GET", "/readyz"): {actor: 200 for actor in ACTORS},
    ("POST", "/api/v1/auth/register"): {actor: 201 for actor in ACTORS},
    ("POST", "/api/v1/auth/login"): {
        "anonymous": 401,
        "user_A": 200,
        "user_B": 200,
        "superadmin": 200,
    },
    ("POST", "/api/v1/auth/refresh"): {
        "anonymous": 401,
        "user_A": 200,
        "user_B": 200,
        "superadmin": 200,
    },
    ("POST", "/api/v1/auth/logout"): {actor: 204 for actor in ACTORS},
    ("GET", "/api/v1/auth/me"): {
        "anonymous": 401,
        "user_A": 200,
        "user_B": 200,
        "superadmin": 200,
    },
    ("POST", "/api/v1/auth/change-password"): {
        "anonymous": 401,
        "user_A": 204,
        "user_B": 204,
        "superadmin": 204,
    },
    ("GET", "/api/v1/settings"): {
        "anonymous": 401,
        "user_A": 200,
        "user_B": 200,
        "superadmin": 200,
    },
    ("PUT", "/api/v1/settings"): {
        "anonymous": 401,
        "user_A": 200,
        "user_B": 200,
        "superadmin": 200,
    },
    ("GET", "/api/v1/cards"): {
        "anonymous": 401,
        "user_A": 200,
        "user_B": 200,
        "superadmin": 200,
    },
    ("POST", "/api/v1/cards"): {
        "anonymous": 401,
        "user_A": 201,
        "user_B": 201,
        "superadmin": 201,
    },
    ("GET", "/api/v1/cards/{card_id}"): {
        "anonymous": 401,
        "user_A": 200,
        "user_B": 404,
        "superadmin": 404,
    },
    ("PATCH", "/api/v1/cards/{card_id}"): {
        "anonymous": 401,
        "user_A": 200,
        "user_B": 404,
        "superadmin": 404,
    },
    ("DELETE", "/api/v1/cards/{card_id}"): {
        "anonymous": 401,
        "user_A": 204,
        "user_B": 404,
        "superadmin": 404,
    },
    ("PUT", "/api/v1/cards/{card_id}/balance"): {
        "anonymous": 401,
        "user_A": 200,
        "user_B": 404,
        "superadmin": 404,
    },
    ("PATCH", "/api/v1/limit-groups/{group_id}"): {
        "anonymous": 401,
        "user_A": 200,
        "user_B": 404,
        "superadmin": 404,
    },
    ("GET", "/api/v1/deals"): {
        "anonymous": 401,
        "user_A": 200,
        "user_B": 200,
        "superadmin": 200,
    },
    ("POST", "/api/v1/deals"): {
        "anonymous": 401,
        "user_A": 201,
        "user_B": 201,
        "superadmin": 201,
    },
    ("POST", "/api/v1/deals/preview"): {
        "anonymous": 401,
        "user_A": 200,
        "user_B": 200,
        "superadmin": 200,
    },
    ("GET", "/api/v1/deals/{deal_id}"): {
        "anonymous": 401,
        "user_A": 200,
        "user_B": 404,
        "superadmin": 404,
    },
    ("PATCH", "/api/v1/deals/{deal_id}"): {
        "anonymous": 401,
        "user_A": 200,
        "user_B": 404,
        "superadmin": 404,
    },
    ("POST", "/api/v1/deals/{deal_id}/restore"): {
        "anonymous": 401,
        "user_A": 200,
        "user_B": 404,
        "superadmin": 404,
    },
    ("POST", "/api/v1/deals/{deal_id}/void"): {
        "anonymous": 401,
        "user_A": 200,
        "user_B": 404,
        "superadmin": 404,
    },
    ("GET", "/api/v1/balances"): OWNED_COLLECTION,
    ("PUT", "/api/v1/balances/exchanges/{platform}"): OWNED_COLLECTION,
    ("GET", "/api/v1/warmup"): OWNED_COLLECTION,
    ("PUT", "/api/v1/warmup/cells"): OWNED_COLLECTION,
    ("PUT", "/api/v1/warmup/notes/{day}"): OWNED_COLLECTION,
    ("GET", "/api/v1/expenses"): OWNED_COLLECTION,
    ("POST", "/api/v1/expenses"): {
        **OWNED_COLLECTION,
        "user_A": 201,
        "user_B": 201,
        "superadmin": 201,
    },
    ("DELETE", "/api/v1/expenses/{expense_id}"): OWNED_OBJECT_NO_CONTENT,
    ("GET", "/api/v1/plans"): OWNED_COLLECTION,
    ("GET", "/api/v1/stats"): OWNED_COLLECTION,
    ("GET", "/api/v1/admin/users"): ADMIN_ONLY,
    ("PATCH", "/api/v1/admin/users/{user_id}"): ADMIN_ONLY,
    ("GET", "/api/v1/admin/users/{user_id}/overview"): ADMIN_ONLY,
    ("GET", "/api/v1/admin/metrics"): ADMIN_ONLY,
    ("GET", "/api/v1/admin/audit"): ADMIN_ONLY,
    ("GET", "/api/v1/export"): OWNED_COLLECTION,
    ("POST", "/api/v1/import/legacy"): OWNED_COLLECTION,
    ("GET", "/api/v1/stats/series"): OWNED_COLLECTION,
    ("PUT", "/api/v1/plans/cells"): {
        **OWNED_COLLECTION,
        "user_A": 204,
        "user_B": 404,
        "superadmin": 404,
    },
}


EXPENSE = {"date": "2025-01-02", "bank": "Monobank", "amount": "5.00", "category": "retail"}


@dataclass(frozen=True)
class Actor:
    email: str
    password: str
    card_id: str | None = None
    limit_group_id: str | None = None
    deal_id: str | None = None


def assert_route_declared(route: tuple[str, str], matrix: Mapping[tuple[str, str], object]) -> None:
    if route not in matrix:
        raise AssertionError(f"Undeclared OpenAPI route: {route[0]} {route[1]}")


def openapi_routes(app: FastAPI) -> set[tuple[str, str]]:
    return {
        (method.upper(), path)
        for path, operations in app.openapi()["paths"].items()
        for method in operations
        if method.lower() in {"get", "post", "put", "patch", "delete"}
    }


@pytest_asyncio.fixture
async def actors(api_app: FastAPI) -> dict[str, Actor]:
    actor_data = {
        "user_A": Actor("matrix-user-a@example.test", "matrix-password-a"),
        "user_B": Actor("matrix-user-b@example.test", "matrix-password-b"),
        "superadmin": Actor("matrix-admin@example.test", "matrix-password-admin"),
    }
    registration_tokens: dict[str, str] = {}
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=api_app),
        base_url="http://test",
    ) as client:
        for actor in actor_data.values():
            response = await client.post(
                "/api/v1/auth/register",
                json={"email": actor.email, "password": actor.password},
            )
            assert response.status_code == 201
            registration_tokens[actor.email] = response.json()["accessToken"]

        user_a = actor_data["user_A"]
        card_response = await client.post(
            "/api/v1/cards",
            headers={"Authorization": f"Bearer {registration_tokens[user_a.email]}"},
            json={
                "bank": "monobank",
                "last4": "1234",
                "isFop": False,
                "dailyLimit": "1000.00",
                "monthlyLimit": "10000.00",
                "dailyOps": 10,
                "monthlyOps": 100,
                "initialBalance": "100.00",
            },
        )
        assert card_response.status_code == 201
        actor_data["user_A"] = Actor(
            user_a.email,
            user_a.password,
            card_id=card_response.json()["id"],
            limit_group_id=card_response.json()["limitGroup"]["id"],
        )
        deal_response = await client.post(
            "/api/v1/deals",
            headers={"Authorization": f"Bearer {registration_tokens[user_a.email]}"},
            json={
                "ts": "2025-01-01T10:00:00Z",
                "platform": "Binance",
                "direction": "sell",
                "uahAmount": "100.00",
                "price": "40.000000",
                "exFeeMode": "none",
                "exFeeCustom": "0",
                "exFeeCustomUnit": "pct",
                "settlement": "transit",
                "allocations": [],
            },
        )
        assert deal_response.status_code == 201
        actor_data["user_A"] = Actor(
            user_a.email,
            user_a.password,
            card_id=card_response.json()["id"],
            limit_group_id=card_response.json()["limitGroup"]["id"],
            deal_id=deal_response.json()["id"],
        )

    superadmin = actor_data["superadmin"]
    async with api_app.state.session_factory() as session:
        user = await session.scalar(select(User).where(User.email == superadmin.email))
        role = await session.scalar(select(Role).where(Role.name == "superadmin"))
        assert user is not None
        assert role is not None
        await session.execute(delete(UserRole).where(UserRole.user_id == user.id))
        session.add(UserRole(user_id=user.id, role_id=role.id))
        await session.commit()
    return actor_data


async def request_route_status(
    app: FastAPI,
    route: tuple[str, str],
    actor_name: str,
    actors: Mapping[str, Actor],
) -> int:
    method, path = route
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        actor = actors.get(actor_name)
        access_token = ""
        if actor is not None and path not in {
            "/healthz",
            "/readyz",
            "/api/v1/auth/register",
            "/api/v1/auth/login",
        }:
            login = await client.post(
                "/api/v1/auth/login",
                json={"email": actor.email, "password": actor.password},
            )
            assert login.status_code == 200
            access_token = login.json()["accessToken"]
        headers = {"Authorization": f"Bearer {access_token}"} if actor is not None else {}
        card_id = actors["user_A"].card_id
        group_id = actors["user_A"].limit_group_id
        deal_id = actors["user_A"].deal_id
        if path.startswith("/api/v1/deals/{deal_id}"):
            assert deal_id is not None
            path = path.replace("{deal_id}", deal_id)
        if path.startswith("/api/v1/cards/{card_id}"):
            assert card_id is not None
            path = path.replace("{card_id}", card_id)
        if path == "/api/v1/limit-groups/{group_id}":
            assert group_id is not None
            path = path.replace("{group_id}", group_id)
        if path == "/healthz" or path == "/readyz":
            response = await client.get(path)
        elif path == "/api/v1/auth/register":
            response = await client.post(
                path,
                json={"email": f"matrix-{uuid4().hex}@example.test", "password": "matrix-password"},
            )
        elif path == "/api/v1/auth/login":
            credentials = (
                {"email": actor.email, "password": actor.password}
                if actor is not None
                else {"email": "missing@example.test", "password": "invalid-password"}
            )
            response = await client.post(path, json=credentials)
        elif path == "/api/v1/auth/refresh":
            response = await client.post(path)
        elif path == "/api/v1/auth/logout":
            response = await client.post(path)
        elif path == "/api/v1/auth/me":
            response = await client.get(path, headers=headers)
        elif path == "/api/v1/auth/change-password":
            if actor is None:
                response = await client.post(
                    path,
                    json={"currentPassword": "current-password", "newPassword": "new-password"},
                )
            else:
                registered = await client.post(
                    "/api/v1/auth/register",
                    json={
                        "email": f"change-{uuid4().hex}@example.test",
                        "password": "current-password",
                    },
                )
                response = await client.post(
                    path,
                    headers={"Authorization": f"Bearer {registered.json()['accessToken']}"},
                    json={"currentPassword": "current-password", "newPassword": "new-password"},
                )
        elif path == "/api/v1/settings":
            if method == "GET":
                response = await client.get(path, headers=headers)
            else:
                response = await client.put(
                    path,
                    headers=headers,
                    json={
                        "usdtRate": "41.650000",
                        "startCapital": "0.00",
                        "turnoverMode": "out",
                        "makerPct": "0.0800",
                        "takerUsdt": "0.07000000",
                        "platforms": ["Binance"],
                        "theme": "light",
                    },
                )
        elif path == "/api/v1/cards":
            if method == "GET":
                response = await client.get(path, headers=headers)
            else:
                response = await client.post(
                    path,
                    headers=headers,
                    json={
                        "bank": "Privatbank",
                        "last4": "4321",
                        "isFop": False,
                        "dailyLimit": "2000.00",
                        "monthlyLimit": "20000.00",
                        "dailyOps": 20,
                        "monthlyOps": 200,
                        "initialBalance": "0.00",
                    },
                )
        elif path == f"/api/v1/cards/{card_id}/balance":
            if actor_name == "user_A":
                current = await client.get(f"/api/v1/cards/{card_id}", headers=headers)
                request_headers = {**headers, "If-Match": current.headers["ETag"]}
            else:
                request_headers = headers
            response = await client.put(
                path,
                headers=request_headers,
                json={"amount": "200.00"},
            )
        elif path == f"/api/v1/cards/{card_id}":
            if method == "GET":
                response = await client.get(path, headers=headers)
            elif method == "PATCH":
                current = await client.get(path, headers=headers)
                request_headers = (
                    {**headers, "If-Match": current.headers["ETag"]}
                    if actor_name == "user_A" and current.status_code == 200
                    else headers
                )
                response = await client.patch(
                    path,
                    headers=request_headers,
                    json={"notes": "matrix update"},
                )
            elif method == "DELETE":
                if actor_name == "user_A":
                    created = await client.post(
                        "/api/v1/cards",
                        headers=headers,
                        json={
                            "bank": "Matrix Bank",
                            "last4": uuid4().hex[:4].upper(),
                            "isFop": False,
                            "dailyLimit": "0.00",
                            "monthlyLimit": "0.00",
                            "dailyOps": 0,
                            "monthlyOps": 0,
                            "initialBalance": "0.00",
                        },
                    )
                    path = f"/api/v1/cards/{created.json()['id']}"
                    etag = created.headers["ETag"]
                    response = await client.delete(
                        path,
                        headers={**headers, "If-Match": etag},
                    )
                else:
                    response = await client.delete(path, headers=headers)
        elif path == "/api/v1/deals":
            if method == "GET":
                response = await client.get(path, headers=headers)
            else:
                response = await client.post(
                    path,
                    headers=headers,
                    json={
                        "ts": "2025-01-01T10:00:00Z",
                        "platform": "Binance",
                        "direction": "sell",
                        "uahAmount": "100.00",
                        "price": "40.000000",
                        "exFeeMode": "none",
                        "exFeeCustom": "0",
                        "exFeeCustomUnit": "pct",
                        "settlement": "transit",
                        "allocations": [],
                    },
                )
        elif path == "/api/v1/deals/preview":
            response = await client.post(
                path,
                headers=headers,
                json={
                    "ts": "2025-01-01T10:00:00Z",
                    "platform": "Binance",
                    "direction": "sell",
                    "uahAmount": "100.00",
                    "price": "40.000000",
                    "exFeeMode": "none",
                    "exFeeCustom": "0",
                    "exFeeCustomUnit": "pct",
                    "settlement": "transit",
                    "allocations": [],
                },
            )
        elif path == f"/api/v1/deals/{deal_id}":
            if method == "GET":
                response = await client.get(path, headers=headers)
            else:
                current = await client.get(path, headers=headers)
                request_headers = (
                    {**headers, "If-Match": current.headers["ETag"]}
                    if actor_name == "user_A" and current.status_code == 200
                    else headers
                )
                response = await client.patch(
                    path,
                    headers=request_headers,
                    json={"memo": "matrix update"},
                )
        elif path in {
            f"/api/v1/deals/{deal_id}/void",
            f"/api/v1/deals/{deal_id}/restore",
        }:
            current = await client.get(f"/api/v1/deals/{deal_id}", headers=headers)
            request_headers = (
                {**headers, "If-Match": current.headers["ETag"]}
                if actor_name == "user_A" and current.status_code == 200
                else headers
            )
            response = await client.post(path, headers=request_headers)
        elif path == f"/api/v1/limit-groups/{group_id}":
            request_headers = {**headers, "If-Match": '"1"'} if actor_name == "user_A" else headers
            response = await client.patch(
                path,
                headers=request_headers,
                json={"warnPct": 80},
            )
        elif path == "/api/v1/balances":
            response = await client.get(path, headers=headers)
        elif path == "/api/v1/balances/exchanges/{platform}":
            response = await client.put(
                "/api/v1/balances/exchanges/Binance", headers=headers, json={"usdt": "10"}
            )
        elif path == "/api/v1/warmup" or (path == "/api/v1/expenses" and method == "GET"):
            response = await client.get(path, headers=headers)
        elif path == "/api/v1/warmup/cells":
            response = await client.put(
                path,
                headers=headers,
                json=[{"date": "2025-01-02", "bank": "Monobank", "amount": "10.00"}],
            )
        elif path == "/api/v1/warmup/notes/{day}":
            response = await client.put(
                "/api/v1/warmup/notes/2025-01-02", headers=headers, json={"note": "matrix"}
            )
        elif path == "/api/v1/expenses":
            response = await client.post(path, headers=headers, json=EXPENSE)
        elif path == "/api/v1/expenses/{expense_id}":
            target = actors["user_A"]
            # Always target a fresh expense owned by user_A.
            login_a = await client.post(
                "/api/v1/auth/login", json={"email": target.email, "password": target.password}
            )
            owner_headers = {"Authorization": f"Bearer {login_a.json()['accessToken']}"}
            created = await client.post("/api/v1/expenses", headers=owner_headers, json=EXPENSE)
            response = await client.delete(
                f"/api/v1/expenses/{created.json()['id']}", headers=headers
            )
        elif path in {"/api/v1/admin/users", "/api/v1/admin/metrics", "/api/v1/admin/audit"}:
            response = await client.get(path, headers=headers)
        elif path.startswith("/api/v1/admin/users/{user_id}"):
            # Target a throwaway user so activation changes never affect the matrix actors.
            target = await client.post(
                "/api/v1/auth/register",
                json={
                    "email": f"admin-target-{uuid4().hex}@example.test",
                    "password": "pw-123456789",
                },
            )
            concrete = path.replace("{user_id}", target.json()["user"]["id"])
            if method == "PATCH":
                response = await client.patch(concrete, headers=headers, json={"isActive": True})
            else:
                response = await client.get(concrete, headers=headers)
        elif path == "/api/v1/export":
            response = await client.get(path, headers=headers)
        elif path == "/api/v1/import/legacy":
            response = await client.post(
                path, headers=headers, params={"dryRun": "true"}, json={"cards": []}
            )
        elif path == "/api/v1/stats":
            response = await client.get(path, headers=headers, params={"period": "30d"})
        elif path == "/api/v1/stats/series":
            response = await client.get(
                path, headers=headers, params={"from": "2025-01-01", "to": "2025-01-08"}
            )
        elif path == "/api/v1/plans":
            response = await client.get(
                path, headers=headers, params={"from": "2025-01-01", "to": "2025-02-01"}
            )
        elif path == "/api/v1/plans/cells":
            # Writing a plan cell onto user_A's card: only user_A may do it.
            response = await client.put(
                path,
                headers=headers,
                json=[{"date": "2025-01-05", "cardId": card_id, "cell": {"amount": "100.00"}}],
            )
        else:
            raise AssertionError(f"No request builder for {method} {path}")
        return response.status_code


def test_authz_matrix_covers_exactly_the_openapi_routes(api_app: FastAPI) -> None:
    assert openapi_routes(api_app) == set(MATRIX)


def test_matrix_rejects_an_undeclared_route() -> None:
    with pytest.raises(AssertionError, match="Undeclared OpenAPI route"):
        assert_route_declared(("GET", "/api/v1/undeclared"), MATRIX)


@pytest.mark.asyncio
async def test_openapi_routes_match_actor_status_matrix(
    api_app: FastAPI,
    actors: Mapping[str, Actor],
) -> None:
    actual_routes = openapi_routes(api_app)
    for route in sorted(actual_routes):
        assert_route_declared(route, MATRIX)
        for actor_name in ACTORS:
            status_code = await request_route_status(api_app, route, actor_name, actors)
            expected = MATRIX[route][actor_name]
            assert status_code == expected, (
                f"{route[0]} {route[1]} as {actor_name}: expected {expected}, got {status_code}"
            )


@pytest.mark.asyncio
async def test_require_rejects_missing_permission() -> None:
    user = CurrentUser(
        id=UUID(int=1),
        email="member@example.test",
        display_name=None,
        timezone="Europe/Kyiv",
        roles=("user",),
        permissions=("cards:read",),
    )

    with pytest.raises(ForbiddenError):
        await require("admin:users:read")(user)
