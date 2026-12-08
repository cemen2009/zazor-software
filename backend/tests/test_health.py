import httpx
import pytest

from app.config import Settings
from app.main import create_app


def make_settings(environment: str = "test") -> Settings:
    values: dict[str, str] = {
        "ENV": environment,
        "DATABASE_URL": "postgresql+asyncpg://zazor:zazor@localhost:5432/zazor",
        "JWT_SECRET": "test-secret-with-at-least-32-bytes",
    }
    if environment == "prod":
        values.update(
            {
                "DATABASE_URL_DIRECT": "postgresql+asyncpg://zazor:zazor@localhost:5432/zazor",
                "SUPERADMIN_EMAIL": "admin@example.test",
                "SUPERADMIN_PASSWORD": "long-development-only-password",
            }
        )
    return Settings(**values)


@pytest.mark.asyncio
async def test_healthz_returns_ok_and_request_id() -> None:
    app = create_app(make_settings())
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        response = await client.get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert response.headers["X-Request-ID"]
    await app.state.db_engine.dispose()


@pytest.mark.asyncio
async def test_openapi_is_available_and_docs_are_enabled_outside_production() -> None:
    app = create_app(make_settings())
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        openapi = await client.get("/api/v1/openapi.json")
        docs = await client.get("/api/v1/docs")

    assert openapi.status_code == 200
    assert "/healthz" in openapi.json()["paths"]
    assert docs.status_code == 200
    await app.state.db_engine.dispose()


@pytest.mark.asyncio
async def test_production_disables_docs_but_keeps_openapi() -> None:
    app = create_app(make_settings("prod"))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        openapi = await client.get("/api/v1/openapi.json")
        docs = await client.get("/api/v1/docs")

    assert openapi.status_code == 200
    assert docs.status_code == 404
    await app.state.db_engine.dispose()
