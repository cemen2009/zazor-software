from datetime import datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from pydantic import Field, field_validator

from app.domain.fees import CustomFeeUnit, Direction, ExchangeFeeMode, Settlement
from app.modules.settings.schemas import CamelModel, DecimalString


class AllocationInput(CamelModel):
    card_id: UUID
    amount: DecimalString = Field(gt=0)
    fee: DecimalString = Field(ge=0)


class DealInput(CamelModel):
    ts: datetime
    platform: str = Field(min_length=1, max_length=120)
    direction: Direction
    uah_amount: DecimalString = Field(gt=0)
    price: DecimalString = Field(gt=0)
    ex_fee_mode: ExchangeFeeMode
    ex_fee_custom: DecimalString = Field(default=Decimal("0"), ge=0)
    ex_fee_custom_unit: CustomFeeUnit = "pct"
    settlement: Settlement
    allocations: list[AllocationInput] = Field(default_factory=list)
    counterparty: str | None = None
    memo: str | None = None

    @field_validator("ts")
    @classmethod
    def timestamp_must_be_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("ts must include a timezone")
        return value


class DealCreate(DealInput):
    pass


class DealPatch(CamelModel):
    ts: datetime | None = None
    platform: str | None = Field(default=None, min_length=1, max_length=120)
    direction: Direction | None = None
    uah_amount: DecimalString | None = Field(default=None, gt=0)
    price: DecimalString | None = Field(default=None, gt=0)
    ex_fee_mode: ExchangeFeeMode | None = None
    ex_fee_custom: DecimalString | None = Field(default=None, ge=0)
    ex_fee_custom_unit: CustomFeeUnit | None = None
    settlement: Settlement | None = None
    allocations: list[AllocationInput] | None = None
    counterparty: str | None = None
    memo: str | None = None

    @field_validator("ts")
    @classmethod
    def timestamp_must_be_aware(cls, value: datetime | None) -> datetime | None:
        if value is not None and (value.tzinfo is None or value.utcoffset() is None):
            raise ValueError("ts must include a timezone")
        return value


class DealAllocationResponse(CamelModel):
    card_id: UUID
    amount: Decimal
    fee: Decimal


class DealDerived(CamelModel):
    qty_usdt: Decimal
    ex_fee_usdt: Decimal
    bank_fees: Decimal
    usdt_net: Decimal
    uah_net: Decimal
    real_price: Decimal
    warnings: list[dict[str, Any]] = Field(default_factory=list)
    usage_after: dict[str, Any] | None = None


class DealResponse(DealDerived):
    id: UUID
    ts: datetime
    platform: str
    direction: Direction
    uah_amount: Decimal
    price: Decimal
    ex_fee_mode: ExchangeFeeMode
    ex_fee_custom: Decimal
    ex_fee_custom_unit: CustomFeeUnit
    settlement: Settlement
    allocations: list[DealAllocationResponse]
    counterparty: str | None
    memo: str | None
    status: Literal["active", "void"]
    voided_at: datetime | None
    posted_at: datetime
    version: int
    created_at: datetime
    updated_at: datetime


class DealPreviewResponse(DealInput, DealDerived):
    pass


class DealListResponse(CamelModel):
    items: list[DealResponse]
    next_cursor: str | None
