from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.deps import CurrentUser, SessionDep, require
from app.domain.time import Period
from app.modules.stats import service
from app.modules.stats.schemas import StatsResponse, StatsSeriesResponse

router = APIRouter(prefix="/api/v1/stats", tags=["stats"])
StatsUser = Annotated[CurrentUser, Depends(require("stats:read"))]


@router.get("", response_model=StatsResponse)
async def get_stats(
    session: SessionDep,
    user: StatsUser,
    period: Period | None = None,
    date_from: Annotated[date | None, Query(alias="from")] = None,
    date_to: Annotated[date | None, Query(alias="to")] = None,
    compare: bool = False,
) -> StatsResponse:
    return await service.get_stats(
        session, user, period=period, date_from=date_from, date_to=date_to, compare=compare
    )


@router.get("/series", response_model=StatsSeriesResponse)
async def get_stats_series(
    session: SessionDep,
    user: StatsUser,
    date_from: Annotated[date, Query(alias="from")],
    date_to: Annotated[date, Query(alias="to")],
) -> StatsSeriesResponse:
    return await service.get_series(session, user, date_from, date_to)
