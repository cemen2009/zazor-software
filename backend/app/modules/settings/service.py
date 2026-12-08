from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.settings import repo
from app.modules.settings.schemas import SettingsResponse, SettingsUpdate


async def get_settings(session: AsyncSession, owner_id: UUID) -> SettingsResponse:
    settings = await repo.get_or_create_settings(session, owner_id)
    await session.commit()
    return SettingsResponse.model_validate(settings)


async def update_settings(
    session: AsyncSession,
    owner_id: UUID,
    values: SettingsUpdate,
) -> SettingsResponse:
    settings = await repo.get_or_create_settings(session, owner_id)
    for field, value in values.model_dump().items():
        setattr(settings, field, value)
    await session.commit()
    await session.refresh(settings)
    return SettingsResponse.model_validate(settings)
