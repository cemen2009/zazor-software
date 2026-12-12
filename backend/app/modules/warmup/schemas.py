from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import Field

from app.modules.settings.schemas import CamelModel, DecimalOut, DecimalString

ExpenseCategory = Literal["retail", "utility", "topup", "other"]


class ExpenseCreate(CamelModel):
    date: date
    bank: str | None = Field(default=None, max_length=120)
    card_id: UUID | None = None
    category: ExpenseCategory = "other"
    amount: DecimalString = Field(ge=0)
    note: str | None = Field(default=None, max_length=2000)


class ExpenseResponse(CamelModel):
    id: UUID
    date: date
    bank: str
    card_id: UUID | None
    category: ExpenseCategory
    amount: DecimalOut
    note: str | None
    posted_at: datetime
    created_at: datetime


class WarmCellInput(CamelModel):
    """One (date, bank) cell. ``amount=null`` clears the cell."""

    date: date
    bank: str = Field(min_length=1, max_length=120)
    amount: DecimalString | None = Field(default=None, ge=0)
    category: ExpenseCategory | None = None
    note: str | None = Field(default=None, max_length=2000)
    card_id: UUID | None = None


class WarmNoteInput(CamelModel):
    note: str = Field(max_length=2000)


class WarmNoteResponse(CamelModel):
    date: date
    note: str


class WarmupResponse(CamelModel):
    expenses: list[ExpenseResponse]
    notes: list[WarmNoteResponse]
