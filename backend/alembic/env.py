import asyncio

from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from alembic import context
from app.config import Settings
from app.db import asyncpg_connect_args, make_asyncpg_url
from app.models.base import Base
from app.modules.audit.models import AuditLog as _AuditLog  # noqa: F401
from app.modules.auth.models import RefreshToken as _RefreshToken  # noqa: F401
from app.modules.cards.models import BalanceCheckpoint as _BalanceCheckpoint  # noqa: F401
from app.modules.cards.models import Card as _Card  # noqa: F401
from app.modules.cards.models import LimitGroup as _LimitGroup  # noqa: F401
from app.modules.deals.models import Deal as _Deal  # noqa: F401
from app.modules.deals.models import DealAllocation as _DealAllocation  # noqa: F401
from app.modules.plans.models import Plan as _Plan  # noqa: F401
from app.modules.plans.models import WarmNote as _WarmNote  # noqa: F401
from app.modules.rbac.models import Permission as _Permission  # noqa: F401
from app.modules.rbac.models import Role as _Role  # noqa: F401
from app.modules.rbac.models import RolePermission as _RolePermission  # noqa: F401
from app.modules.rbac.models import UserRole as _UserRole  # noqa: F401
from app.modules.settings.models import UserSettings as _UserSettings  # noqa: F401
from app.modules.users.models import User as _User  # noqa: F401
from app.modules.warmup.models import Expense as _Expense  # noqa: F401

config = context.config
target_metadata = Base.metadata


def migration_database_url() -> str:
    configured_url = config.attributes.get("database_url")
    if isinstance(configured_url, str):
        return configured_url
    settings = Settings()
    return settings.database_url_direct or settings.database_url


def run_migrations(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    database_url = migration_database_url()
    connectable: AsyncEngine = create_async_engine(
        make_asyncpg_url(database_url),
        poolclass=pool.NullPool,
        connect_args=asyncpg_connect_args(database_url),
    )
    async with connectable.connect() as connection:
        await connection.run_sync(run_migrations)
    await connectable.dispose()


def run_migrations_offline() -> None:
    database_url = migration_database_url()
    context.configure(
        url=str(make_asyncpg_url(database_url)),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_async_migrations())
