from uuid import uuid4

from sqlalchemy.engine import URL, make_url
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)


def make_asyncpg_url(database_url: str) -> URL:
    url = make_url(database_url)
    if url.drivername in {"postgres", "postgresql"}:
        url = url.set(drivername="postgresql+asyncpg")
    query = dict(url.query)
    query.pop("sslmode", None)
    query.pop("channel_binding", None)  # libpq-only option (Neon adds it); asyncpg rejects it
    query["prepared_statement_cache_size"] = "0"
    return url.set(query=query)


def asyncpg_connect_args(database_url: str) -> dict[str, object]:
    connect_args: dict[str, object] = {
        "timeout": 15,
        "statement_cache_size": 0,
        "prepared_statement_name_func": lambda: f"__asyncpg_{uuid4()}__",
    }
    ssl_mode = make_url(database_url).query.get("sslmode")
    if isinstance(ssl_mode, str):
        connect_args["ssl"] = ssl_mode
    return connect_args


def create_database_engine(database_url: str) -> AsyncEngine:
    return create_async_engine(
        make_asyncpg_url(database_url),
        pool_size=3,
        max_overflow=2,
        pool_pre_ping=True,
        connect_args=asyncpg_connect_args(database_url),
    )


def create_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
