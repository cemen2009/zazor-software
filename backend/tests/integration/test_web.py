"""T5.1 — static SPA serving, fallback, security headers, request limits."""

from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest
import pytest_asyncio

from app.config import Settings
from app.main import create_app


@pytest_asyncio.fixture
async def web_client(
    migrated_database_url: str, tmp_path: Path
) -> AsyncIterator[httpx.AsyncClient]:
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<!doctype html><div id=root></div>", encoding="utf-8")
    (tmp_path / "assets" / "index-AbC123.js").write_text("console.log(1)", encoding="utf-8")
    (tmp_path / "favicon.svg").write_text("<svg/>", encoding="utf-8")
    (tmp_path.parent / "secret.txt").write_text("nope", encoding="utf-8")
    settings = Settings(
        ENV="prod",
        DATABASE_URL=migrated_database_url,
        DATABASE_URL_DIRECT=migrated_database_url,
        JWT_SECRET="test-secret-with-at-least-32-bytes",
        SUPERADMIN_EMAIL="web-admin@example.test",
        SUPERADMIN_PASSWORD="web-admin-password",
        STATIC_DIR=str(tmp_path),
    )
    app = create_app(settings)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        yield client
    await app.state.db_engine.dispose()


@pytest.mark.asyncio
async def test_spa_fallback_and_caching(web_client: httpx.AsyncClient) -> None:
    for path in ("/", "/#/cards", "/cards", "/some/deep/link"):
        response = await web_client.get(path)
        assert response.status_code == 200, path
        assert "<div id=root>" in response.text
        assert response.headers["cache-control"] == "no-cache"

    asset = await web_client.get("/assets/index-AbC123.js")
    assert asset.status_code == 200
    assert asset.headers["cache-control"] == "public, max-age=31536000, immutable"
    favicon = await web_client.get("/favicon.svg")
    assert favicon.headers["cache-control"] == "no-cache"

    traversal = await web_client.get("/../secret.txt")
    assert "nope" not in traversal.text


@pytest.mark.asyncio
async def test_unknown_api_paths_are_json_404(web_client: httpx.AsyncClient) -> None:
    for path in ("/api/v1/nope", "/api/whatever/deep"):
        response = await web_client.get(path)
        assert response.status_code == 404
        assert response.headers["content-type"].startswith("application/problem+json")
        assert response.json()["code"] == "not_found"
    health = await web_client.get("/healthz")
    assert health.json() == {"status": "ok"}


@pytest.mark.asyncio
async def test_security_headers_and_body_limits(web_client: httpx.AsyncClient) -> None:
    response = await web_client.get("/")
    csp = response.headers["content-security-policy"]
    assert "default-src 'self'" in csp and "frame-ancestors 'none'" in csp
    assert "googleapis" not in csp and "gstatic" not in csp
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["referrer-policy"] == "same-origin"
    assert "camera=()" in response.headers["permissions-policy"]
    assert response.headers["strict-transport-security"].startswith("max-age=")
    api = await web_client.get("/api/v1/auth/me")
    assert api.headers["x-content-type-options"] == "nosniff"

    big = await web_client.post(
        "/api/v1/auth/login",
        content=b"{" + b" " * (300 * 1024) + b"}",
        headers={"Content-Type": "application/json"},
    )
    assert big.status_code == 413
    assert big.json()["code"] == "payload_too_large"
