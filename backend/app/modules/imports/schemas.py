"""Legacy (localStorage ``DataState``) and ``zazor-export-v2`` shapes, plus the import report."""

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field

from app.modules.settings.schemas import CamelModel, DecimalOut


def _number(value: object) -> object:
    """JSON numbers arrive as ``Decimal`` (parse_float) or ``int``; also accept numeric strings."""
    if isinstance(value, bool):
        raise ValueError("Expected a number")
    if isinstance(value, int | float):
        return Decimal(str(value))
    return value


Num = Annotated[Decimal, BeforeValidator(_number)]


class LegacyModel(BaseModel):
    # Old exports may carry fields from earlier app versions: ignore extras, validate the rest.
    model_config = ConfigDict(extra="ignore", populate_by_name=True)


class LegacyCard(LegacyModel):
    id: str = Field(min_length=1, max_length=200)
    bank: str = Field(min_length=1, max_length=120)
    nickname: str = Field(default="", max_length=200)
    number: str | None = Field(default=None, max_length=64)
    last4: str | None = Field(default=None, max_length=8)
    is_fop: bool = Field(default=False, alias="isFop")
    status: Literal["active", "paused", "blocked", "archived"] = "active"
    block_reason: str = Field(default="", alias="blockReason", max_length=2000)
    balance_base: Num = Field(default=Decimal("0"), alias="balanceBase")
    balance_set_at: datetime | None = Field(default=None, alias="balanceSetAt")
    frozen: Num = Field(default=Decimal("0"), ge=0)
    frozen_reason: str = Field(default="", alias="frozenReason", max_length=2000)
    daily_limit: Num = Field(default=Decimal("0"), alias="dailyLimit", ge=0)
    monthly_limit: Num = Field(default=Decimal("0"), alias="monthlyLimit", ge=0)
    daily_ops: int = Field(default=0, alias="dailyOps", ge=0)
    monthly_ops: int = Field(default=0, alias="monthlyOps", ge=0)
    max_single: Num | None = Field(default=None, alias="maxSingle")
    default_fee_pct: Num = Field(default=Decimal("0"), alias="defaultFeePct", ge=0)
    default_fee_fixed: Num = Field(default=Decimal("0"), alias="defaultFeeFixed", ge=0)
    warn_pct: int = Field(default=70, alias="warnPct", ge=0, le=100)
    notes: str = Field(default="", max_length=5000)
    created_at: datetime | None = Field(default=None, alias="createdAt")


class LegacyAllocation(LegacyModel):
    card_id: str = Field(alias="cardId", max_length=200)
    amount: Num
    fee: Num = Decimal("0")


class LegacyDeal(LegacyModel):
    id: str = Field(min_length=1, max_length=200)
    ts: datetime
    platform: str = Field(min_length=1, max_length=120)
    direction: Literal["sell", "buy"]
    uah: Num
    price: Num
    ex_fee_mode: Literal["none", "maker", "taker", "custom"] = Field(
        default="none", alias="exFeeMode"
    )
    ex_fee_custom: Num = Field(default=Decimal("0"), alias="exFeeCustom", ge=0)
    ex_fee_custom_unit: Literal["pct", "usdt"] = Field(default="pct", alias="exFeeCustomUnit")
    ex_fee: Num = Field(default=Decimal("0"), alias="exFee", ge=0)
    settlement: Literal["cards", "transit"] = "cards"
    allocations: list[LegacyAllocation] = Field(default_factory=list, max_length=100)
    counterparty: str = Field(default="", max_length=500)
    memo: str = Field(default="", max_length=5000)
    created_at: datetime | None = Field(default=None, alias="createdAt")


class LegacyExpense(LegacyModel):
    id: str = Field(min_length=1, max_length=200)
    date: date
    card_id: str = Field(default="", alias="cardId", max_length=200)
    bank: str | None = Field(default=None, max_length=120)
    category: Literal["retail", "utility", "topup", "other"] = "other"
    amount: Num
    note: str = Field(default="", max_length=2000)


class LegacyPlanCell(LegacyModel):
    amount: Num = Decimal("0")
    comment: str | None = Field(default=None, max_length=2000)
    done: bool | None = None


class LegacyExchangeBalance(LegacyModel):
    base: Num
    set_at: datetime = Field(alias="setAt")


class LegacySettings(LegacyModel):
    usdt_rate: Num = Field(default=Decimal("41.65"), alias="usdtRate", gt=0)
    start_capital: Num = Field(default=Decimal("0"), alias="startCapital", ge=0)
    turnover_mode: Literal["in", "out", "both"] = Field(default="out", alias="turnoverMode")
    maker_pct: Num = Field(default=Decimal("0.08"), alias="makerPct", ge=0)
    taker_usdt: Num = Field(default=Decimal("0.07"), alias="takerUsdt", ge=0)
    platforms: list[Annotated[str, Field(min_length=1, max_length=120)]] = Field(
        default_factory=lambda: ["Binance", "Bybit", "OKX"], max_length=50
    )
    exchange_balances: dict[str, LegacyExchangeBalance] = Field(
        default_factory=dict, alias="exchangeBalances", max_length=50
    )
    theme: Literal["light", "dark"] = "light"


class LegacyData(LegacyModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    cards: list[LegacyCard] = Field(default_factory=list, max_length=500)
    deals: list[LegacyDeal] = Field(default_factory=list, max_length=50000)
    expenses: list[LegacyExpense] = Field(default_factory=list, max_length=50000)
    plans: dict[str, LegacyPlanCell] = Field(default_factory=dict, max_length=50000)
    warm_notes: dict[str, Annotated[str, Field(max_length=2000)]] = Field(
        default_factory=dict, alias="warmNotes", max_length=5000
    )
    settings: LegacySettings = Field(default_factory=LegacySettings)


# ---------- zazor-export-v2 ----------


class ExportSettings(CamelModel):
    usdt_rate: DecimalOut
    start_capital: DecimalOut
    turnover_mode: Literal["in", "out", "both"]
    maker_pct: DecimalOut
    taker_usdt: DecimalOut
    platforms: list[str]
    theme: Literal["light", "dark"]


class ExportLimitGroup(CamelModel):
    id: UUID
    kind: Literal["bank", "fop"]
    bank: str
    daily_limit: DecimalOut
    monthly_limit: DecimalOut
    daily_ops: int
    monthly_ops: int
    warn_pct: int


class ExportCard(CamelModel):
    id: UUID
    limit_group_id: UUID
    bank: str
    nickname: str | None
    last4: str
    is_fop: bool
    status: Literal["active", "paused", "blocked", "archived"]
    block_reason: str | None
    frozen_amount: DecimalOut
    frozen_reason: str | None
    max_single: DecimalOut | None
    default_fee_pct: DecimalOut
    default_fee_fixed: DecimalOut
    notes: str | None
    created_at: datetime


class ExportCheckpoint(CamelModel):
    subject_type: Literal["card", "exchange"]
    card_id: UUID | None
    platform: str | None
    amount: DecimalOut
    as_of: datetime


class ExportAllocation(CamelModel):
    card_id: UUID
    amount: DecimalOut
    fee: DecimalOut


class ExportDeal(CamelModel):
    id: UUID
    ts: datetime
    platform: str
    direction: Literal["sell", "buy"]
    uah_amount: DecimalOut
    price: DecimalOut
    ex_fee_mode: Literal["none", "maker", "taker", "custom"]
    ex_fee_custom: DecimalOut
    ex_fee_custom_unit: Literal["pct", "usdt"]
    ex_fee_usdt: DecimalOut
    settlement: Literal["cards", "transit"]
    allocations: list[ExportAllocation]
    counterparty: str | None
    memo: str | None
    status: Literal["active", "void"]
    voided_at: datetime | None
    posted_at: datetime


class ExportExpense(CamelModel):
    id: UUID
    date: date
    bank: str
    card_id: UUID | None
    category: Literal["retail", "utility", "topup", "other"]
    amount: DecimalOut
    note: str | None
    posted_at: datetime


class ExportPlan(CamelModel):
    date: date
    card_id: UUID
    amount: DecimalOut
    comment: str | None
    done: bool


class ExportNote(CamelModel):
    date: date
    note: str


class ExportV2(CamelModel):
    format: Literal["zazor-export-v2"]
    exported_at: datetime
    settings: ExportSettings
    limit_groups: list[ExportLimitGroup]
    cards: list[ExportCard]
    balance_checkpoints: list[ExportCheckpoint]
    deals: list[ExportDeal]
    expenses: list[ExportExpense]
    plans: list[ExportPlan]
    warm_notes: list[ExportNote]


# ---------- Report ----------


class SkippedItem(CamelModel):
    entity: str
    id: str
    reason: str


class ImportReport(CamelModel):
    format: Literal["legacy", "zazor-export-v2"]
    dry_run: bool
    replaced: bool
    cards: int
    deals: int
    expenses: int
    plans: int
    notes: int
    skipped: list[SkippedItem]


def json_object(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError("Top-level JSON value must be an object")
    return value
