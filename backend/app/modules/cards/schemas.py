from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import Field, field_validator

from app.modules.settings.schemas import CamelModel, DecimalOut, DecimalString

CardStatus = Literal["active", "paused", "blocked", "archived"]
LimitKind = Literal["bank", "fop"]
Tone = Literal["none", "pos", "warn", "neg"]


class CardCreate(CamelModel):
    bank: str = Field(min_length=1, max_length=120)
    nickname: str | None = Field(default=None, max_length=120)
    last4: str = Field(min_length=4, max_length=4)
    is_fop: bool = False
    daily_limit: DecimalString = Field(ge=0)
    monthly_limit: DecimalString = Field(ge=0)
    daily_ops: int = Field(ge=0)
    monthly_ops: int = Field(ge=0)
    warn_pct: int = Field(default=70, ge=0, le=100)
    initial_balance: DecimalString
    status: CardStatus = "active"
    block_reason: str | None = None
    frozen_amount: DecimalString = Decimal("0")
    frozen_reason: str | None = None
    max_single: DecimalString | None = None
    default_fee_pct: DecimalString = Decimal("0.08")
    default_fee_fixed: DecimalString = Decimal("0")
    notes: str | None = None

    @field_validator("last4")
    @classmethod
    def normalize_last4(cls, value: str) -> str:
        normalized = value.upper()
        if not normalized.isalnum():
            raise ValueError("last4 must contain four letters or digits")
        return normalized


class CardPatch(CamelModel):
    nickname: str | None = None
    status: CardStatus | None = None
    block_reason: str | None = None
    frozen_amount: DecimalString | None = None
    frozen_reason: str | None = None
    max_single: DecimalString | None = None
    default_fee_pct: DecimalString | None = None
    default_fee_fixed: DecimalString | None = None
    notes: str | None = None


class LimitGroupPatch(CamelModel):
    daily_limit: DecimalString | None = None
    monthly_limit: DecimalString | None = None
    daily_ops: int | None = Field(default=None, ge=0)
    monthly_ops: int | None = Field(default=None, ge=0)
    warn_pct: int | None = Field(default=None, ge=0, le=100)


class BalanceUpdate(CamelModel):
    amount: DecimalString


class LimitGroupResponse(CamelModel):
    id: UUID
    kind: LimitKind
    bank: str
    daily_limit: DecimalOut
    monthly_limit: DecimalOut
    daily_ops: int
    monthly_ops: int
    warn_pct: int
    version: int


class UsageWindowResponse(CamelModel):
    turnover: DecimalOut
    ops: int


class UsageTonesResponse(CamelModel):
    day_turnover: Tone
    month_turnover: Tone
    day_ops: Tone
    month_ops: Tone


class CardUsageResponse(CamelModel):
    day: UsageWindowResponse
    month: UsageWindowResponse
    tones: UsageTonesResponse


class CardResponse(CamelModel):
    id: UUID
    bank: str
    nickname: str | None
    last4: str
    is_fop: bool
    status: CardStatus
    block_reason: str | None
    frozen_amount: DecimalOut
    frozen_reason: str | None
    max_single: DecimalOut | None
    default_fee_pct: DecimalOut
    default_fee_fixed: DecimalOut
    notes: str | None
    version: int
    created_at: datetime
    limit_group: LimitGroupResponse
    balance: DecimalOut | None = None
    usage: CardUsageResponse | None = None
    tone: Tone | None = None


def to_version_tag(version: int) -> str:
    return f'"{version}"'
