from datetime import date, datetime
from typing import Any
from uuid import UUID

from app.modules.settings.schemas import CamelModel, DecimalOut


class AdminUser(CamelModel):
    id: UUID
    email: str
    display_name: str | None
    is_active: bool
    roles: list[str]
    created_at: datetime
    last_login_at: datetime | None
    cards: int
    deals: int


class AdminUserList(CamelModel):
    items: list[AdminUser]


class AdminUserPatch(CamelModel):
    is_active: bool


class UserOverview(CamelModel):
    """Aggregates only: never raw deals, card numbers/last4 or notes."""

    user: AdminUser
    cards_by_status: dict[str, int]
    limit_groups: int
    deals_active: int
    deals_void: int
    turnover_uah: DecimalOut
    first_deal_at: datetime | None
    last_deal_at: datetime | None
    expenses: int
    expenses_uah: DecimalOut
    plans: int


class DayCount(CamelModel):
    date: date
    count: int


class AdminMetrics(CamelModel):
    users: int
    active_users: int
    cards: int
    deals: int
    expenses: int
    db_size_bytes: int
    db_limit_bytes: int
    signups_per_day: list[DayCount]
    deals_per_day: list[DayCount]


class AuditEntry(CamelModel):
    id: int
    ts: datetime
    actor_user_id: UUID | None
    actor_email: str | None
    action: str
    target_type: str | None
    target_id: str | None
    ip: str | None
    user_agent: str | None
    meta: dict[str, Any]


class AuditList(CamelModel):
    items: list[AuditEntry]
    next_cursor: str | None
