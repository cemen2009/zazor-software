from datetime import date
from typing import Annotated

from fastapi import APIRouter, Body, Depends, Query, Response, status

from app.deps import CurrentUser, SessionDep, require
from app.modules.plans import service
from app.modules.plans.schemas import PlanCellUpdate, PlansResponse

router = APIRouter(prefix="/api/v1/plans", tags=["plans"])


@router.get("", response_model=PlansResponse)
async def get_plans(
    session: SessionDep,
    user: Annotated[CurrentUser, Depends(require("plans:read"))],
    date_from: Annotated[date, Query(alias="from")],
    date_to: Annotated[date, Query(alias="to")],
) -> PlansResponse:
    return await service.get_plans(session, user, date_from, date_to)


@router.put("/cells", status_code=status.HTTP_204_NO_CONTENT)
async def put_plan_cells(
    session: SessionDep,
    user: Annotated[CurrentUser, Depends(require("plans:write"))],
    cells: Annotated[list[PlanCellUpdate], Body(max_length=2000)],
) -> Response:
    await service.put_cells(session, user, cells)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
