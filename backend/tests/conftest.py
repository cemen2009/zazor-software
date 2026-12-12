import os
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import httpx
import pytest
import pytest_asyncio
from alembic.config import Config
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool
from testcontainers.community.postgres import PostgresContainer
from testcontainers.core.config import testcontainers_config

from alembic import command
from app.config import Settings
from app.db import asyncpg_connect_args, make_asyncpg_url
from app.main import create_app
from app.modules.rbac.catalog import seed_rbac

testcontainers_config.ryuk_disabled = True
# Tests must not pick up a developer's local .env (cookie flags, superadmin, demo seed...).
Settings.model_config["env_file"] = None


@pytest.fixture(scope="session")
def postgres_database_url() -> Iterator[str]:
    # Escape hatch for machines without Docker: point at an empty, disposable database.
    external_url = os.environ.get("TEST_DATABASE_URL")
    if external_url:
        yield external_url
        return
    with PostgresContainer(
        "postgres:17-alpine",
        username="zazor_test",
        password="zazor_test",
        dbname="zazor_test",
    ) as postgres:
        host = postgres.get_container_host_ip()
        port = postgres.get_exposed_port(5432)
        try:
            yield f"postgresql+asyncpg://zazor_test:zazor_test@{host}:{port}/zazor_test"
        finally:
            postgres.get_wrapped_container().exec_run(
                ["pg_ctl", "-D", "/var/lib/postgresql/data", "-m", "fast", "-w", "stop"],
                user="postgres",
            )


@pytest.fixture(scope="session")
def migrated_database_url(postgres_database_url: str) -> Iterator[str]:
    alembic_ini = Path(__file__).parents[1] / "alembic.ini"
    config = Config(str(alembic_ini))
    config.attributes["database_url"] = postgres_database_url
    command.upgrade(config, "head")
    try:
        yield postgres_database_url
    finally:
        command.downgrade(config, "base")


@pytest_asyncio.fixture
async def db_session(migrated_database_url: str) -> AsyncIterator[AsyncSession]:
    engine: AsyncEngine = create_async_engine(
        make_asyncpg_url(migrated_database_url),
        poolclass=NullPool,
        connect_args=asyncpg_connect_args(migrated_database_url),
    )
    async with engine.connect() as connection:
        transaction = await connection.begin()
        factory = async_sessionmaker(
            bind=connection,
            expire_on_commit=False,
            join_transaction_mode="create_savepoint",
        )
        async with factory() as session:
            try:
                yield session
            finally:
                await transaction.rollback()
    await engine.dispose()


@pytest_asyncio.fixture
async def api_app(migrated_database_url: str) -> AsyncIterator[FastAPI]:
    settings = Settings(
        ENV="test",
        DATABASE_URL=migrated_database_url,
        JWT_SECRET="test-secret-with-at-least-32-bytes",
        SUPERADMIN_EMAIL="reserved@example.test",
    )
    app = create_app(settings)
    async with app.state.session_factory() as session:
        await seed_rbac(session)
        await session.commit()
    yield app
    await app.state.db_engine.dispose()


@pytest_asyncio.fixture
async def api_client(api_app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=api_app),
        base_url="http://test",
    ) as client:
        yield client
