from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.deps import CurrentUser, RequestContextDep, SessionDep, require
from app.modules.admin import service
from app.modules.admin.schemas import (
    AdminMetrics,
    AdminUser,
    AdminUserList,
    AdminUserPatch,
    AuditList,
    UserOverview,
)

router = APIRouter(prefix="/api/v1/admin", tags=["admin"])


@router.get("/users", response_model=AdminUserList)
async def list_users(
    session: SessionDep,
    _admin: Annotated[CurrentUser, Depends(require("admin:users:read"))],
) -> AdminUserList:
    return await service.list_users(session)


@router.patch("/users/{user_id}", response_model=AdminUser)
async def patch_user(
    user_id: UUID,
    body: AdminUserPatch,
    session: SessionDep,
    context: RequestContextDep,
    admin: Annotated[CurrentUser, Depends(require("admin:users:write"))],
) -> AdminUser:
    return await service.patch_user(session, admin, user_id, body, context)


@router.get("/users/{user_id}/overview", response_model=UserOverview)
async def user_overview(
    user_id: UUID,
    session: SessionDep,
    context: RequestContextDep,
    admin: Annotated[CurrentUser, Depends(require("admin:data:read_any"))],
) -> UserOverview:
    return await service.user_overview(session, admin, user_id, context)


@router.get("/metrics", response_model=AdminMetrics)
async def metrics(
    session: SessionDep,
    admin: Annotated[CurrentUser, Depends(require("admin:metrics:read"))],
) -> AdminMetrics:
    return await service.metrics(session, admin)


@router.get("/audit", response_model=AuditList)
async def list_audit(
    session: SessionDep,
    _admin: Annotated[CurrentUser, Depends(require("admin:audit:read"))],
    actor: UUID | None = None,
    action: str | None = Query(default=None, max_length=100),
    from_ts: Annotated[datetime | None, Query(alias="from")] = None,
    to_ts: Annotated[datetime | None, Query(alias="to")] = None,
    cursor: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
) -> AuditList:
    return await service.list_audit(
        session,
        actor=actor,
        action=action,
        from_ts=from_ts,
        to_ts=to_ts,
        cursor=cursor,
        limit=limit,
    )
