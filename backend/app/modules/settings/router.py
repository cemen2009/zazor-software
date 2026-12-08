from typing import Annotated

from fastapi import APIRouter, Depends

from app.deps import CurrentUser, SessionDep, require
from app.modules.settings import service
from app.modules.settings.schemas import SettingsResponse, SettingsUpdate

router = APIRouter(prefix="/api/v1/settings", tags=["settings"])
SettingsReadUser = Annotated[CurrentUser, Depends(require("settings:read"))]
SettingsWriteUser = Annotated[CurrentUser, Depends(require("settings:write"))]


@router.get("", response_model=SettingsResponse)
async def get_settings(session: SessionDep, user: SettingsReadUser) -> SettingsResponse:
    return await service.get_settings(session, user.id)


@router.put("", response_model=SettingsResponse)
async def update_settings(
    body: SettingsUpdate,
    session: SessionDep,
    user: SettingsWriteUser,
) -> SettingsResponse:
    return await service.update_settings(session, user.id, body)
