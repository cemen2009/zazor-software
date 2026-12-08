from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.settings.models import UserSettings


async def get_settings(session: AsyncSession, owner_id: UUID) -> UserSettings | None:
    return await session.get(UserSettings, owner_id)


async def get_or_create_settings(session: AsyncSession, owner_id: UUID) -> UserSettings:
    settings = await get_settings(session, owner_id)
    if settings is None:
        settings = UserSettings(owner_id=owner_id)
        session.add(settings)
        await session.flush()
    return settings
