from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Body, Depends, Query, Response, status

from app.deps import CurrentUser, SessionDep, require
from app.modules.warmup import service
from app.modules.warmup.schemas import (
    ExpenseCreate,
    ExpenseResponse,
    WarmCellInput,
    WarmNoteInput,
    WarmNoteResponse,
    WarmupResponse,
)

router = APIRouter(prefix="/api/v1", tags=["warmup"])
WarmupReadUser = Annotated[CurrentUser, Depends(require("warmup:read"))]
WarmupWriteUser = Annotated[CurrentUser, Depends(require("warmup:write"))]
FromDate = Annotated[date | None, Query(alias="from")]
ToDate = Annotated[date | None, Query(alias="to")]


@router.get("/warmup", response_model=WarmupResponse)
async def get_warmup(
    session: SessionDep,
    user: WarmupReadUser,
    date_from: FromDate = None,
    date_to: ToDate = None,
) -> WarmupResponse:
    return await service.get_warmup(session, user, date_from, date_to)


@router.put("/warmup/cells", response_model=WarmupResponse)
async def put_warmup_cells(
    session: SessionDep,
    user: WarmupWriteUser,
    cells: Annotated[list[WarmCellInput], Body(max_length=1000)],
) -> WarmupResponse:
    return await service.put_cells(session, user, cells)


@router.put("/warmup/notes/{day}", response_model=WarmNoteResponse)
async def put_warmup_note(
    day: date,
    body: WarmNoteInput,
    session: SessionDep,
    user: WarmupWriteUser,
) -> WarmNoteResponse:
    return await service.put_note(session, user, day, body)


@router.get("/expenses", response_model=list[ExpenseResponse])
async def list_expenses(
    session: SessionDep,
    user: WarmupReadUser,
    date_from: FromDate = None,
    date_to: ToDate = None,
) -> list[ExpenseResponse]:
    return await service.list_expenses(session, user, date_from, date_to)


@router.post("/expenses", response_model=ExpenseResponse, status_code=status.HTTP_201_CREATED)
async def create_expense(
    body: ExpenseCreate,
    session: SessionDep,
    user: WarmupWriteUser,
) -> ExpenseResponse:
    return await service.create_expense(session, user, body)


@router.delete("/expenses/{expense_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_expense(
    expense_id: UUID,
    session: SessionDep,
    user: WarmupWriteUser,
) -> Response:
    await service.delete_expense(session, user, expense_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
