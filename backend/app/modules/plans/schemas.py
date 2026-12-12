from datetime import date
from uuid import UUID

from pydantic import Field

from app.modules.settings.schemas import CamelModel, DecimalOut, DecimalString


class PlanCellInput(CamelModel):
    amount: DecimalString = Field(ge=0)
    comment: str | None = Field(default=None, max_length=2000)
    done: bool = False


class PlanCellUpdate(CamelModel):
    """``cell=null`` (or an empty cell: zero amount and no comment) deletes it."""

    date: date
    card_id: UUID
    cell: PlanCellInput | None


class PlanCellResponse(CamelModel):
    date: date
    card_id: UUID
    amount: DecimalOut
    comment: str | None
    done: bool


class PlanFactResponse(CamelModel):
    date: date
    card_id: UUID
    amount: DecimalOut


class PlanGroupUsage(CamelModel):
    """Limit-group usage over the calendar month containing ``from`` (user timezone)."""

    limit_group_id: UUID
    turnover: DecimalOut
    ops: int


class PlansResponse(CamelModel):
    cells: list[PlanCellResponse]
    fact: list[PlanFactResponse]
    group_usage: list[PlanGroupUsage]
