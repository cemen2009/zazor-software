from collections.abc import Mapping
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.deps import RequestContext
from app.modules.audit.models import AuditLog


def record(
    session: AsyncSession,
    actor: UUID | None,
    action: str,
    target_type: str | None = None,
    target_id: str | None = None,
    meta: Mapping[str, Any] | None = None,
    request_context: RequestContext | None = None,
) -> None:
    session.add(
        AuditLog(
            actor_user_id=actor,
            action=action,
            target_type=target_type,
            target_id=target_id,
            ip=request_context.ip if request_context else None,
            user_agent=request_context.user_agent if request_context else None,
            meta=dict(meta or {}),
        )
    )
