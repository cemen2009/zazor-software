from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Response, status

from app.deps import CurrentUser, SessionDep, require
from app.domain.fees import Direction, Settlement
from app.domain.time import Period
from app.modules.deals import service
from app.modules.deals.schemas import (
    DealCreate,
    DealListResponse,
    DealPatch,
    DealPreviewResponse,
    DealResponse,
)

router = APIRouter(prefix="/api/v1/deals", tags=["deals"])
DealsReadUser = Annotated[CurrentUser, Depends(require("deals:read"))]
DealsWriteUser = Annotated[CurrentUser, Depends(require("deals:write"))]


@router.get("", response_model=DealListResponse)
async def list_deals(
    session: SessionDep,
    user: DealsReadUser,
    from_ts: Annotated[datetime | None, Query(alias="from")] = None,
    to_ts: Annotated[datetime | None, Query(alias="to")] = None,
    period: Period | None = None,
    platform: str | None = None,
    direction: Direction | None = None,
    settlement: Settlement | None = None,
    card_id: Annotated[UUID | None, Query(alias="cardId")] = None,
    query: Annotated[str | None, Query(alias="q")] = None,
    include_voided: Annotated[bool, Query(alias="includeVoided")] = False,
    limit: int = Query(default=50, ge=1, le=200),
    cursor: str | None = None,
) -> DealListResponse:
    return await service.list_deals(
        session,
        user,
        from_ts=from_ts,
        to_ts=to_ts,
        period=period,
        platform=platform,
        direction=direction,
        settlement=settlement,
        card_id=card_id,
        query=query,
        include_voided=include_voided,
        limit=limit,
        cursor=cursor,
    )


@router.post("", response_model=DealResponse, status_code=status.HTTP_201_CREATED)
async def create_deal(
    body: DealCreate,
    response: Response,
    session: SessionDep,
    user: DealsWriteUser,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> DealResponse:
    deal, _created = await service.create_deal(session, user, body, idempotency_key)
    response.headers["ETag"] = f'"{deal.version}"'
    return deal


@router.post("/preview", response_model=DealPreviewResponse)
async def preview_deal(
    body: DealCreate,
    session: SessionDep,
    user: Annotated[CurrentUser, Depends(require("deals:read"))],
    exclude_deal_id: Annotated[UUID | None, Query(alias="excludeDealId")] = None,
) -> DealPreviewResponse:
    return await service.preview_deal(session, user, body, exclude_deal_id=exclude_deal_id)


@router.get("/{deal_id}", response_model=DealResponse)
async def get_deal(
    deal_id: UUID,
    response: Response,
    session: SessionDep,
    user: DealsReadUser,
) -> DealResponse:
    deal = await service.get_deal(session, user, deal_id)
    response.headers["ETag"] = f'"{deal.version}"'
    return deal


@router.patch("/{deal_id}", response_model=DealResponse)
async def patch_deal(
    deal_id: UUID,
    body: DealPatch,
    response: Response,
    session: SessionDep,
    user: DealsWriteUser,
    if_match: Annotated[str | None, Header(alias="If-Match")] = None,
) -> DealResponse:
    deal = await service.patch_deal(session, user, deal_id, body, if_match)
    response.headers["ETag"] = f'"{deal.version}"'
    return deal


@router.post("/{deal_id}/void", response_model=DealResponse)
async def void_deal(
    deal_id: UUID,
    response: Response,
    session: SessionDep,
    user: DealsWriteUser,
    if_match: Annotated[str | None, Header(alias="If-Match")] = None,
) -> DealResponse:
    deal = await service.set_deal_status(session, user, deal_id, if_match, status="void")
    response.headers["ETag"] = f'"{deal.version}"'
    return deal


@router.post("/{deal_id}/restore", response_model=DealResponse)
async def restore_deal(
    deal_id: UUID,
    response: Response,
    session: SessionDep,
    user: DealsWriteUser,
    if_match: Annotated[str | None, Header(alias="If-Match")] = None,
) -> DealResponse:
    deal = await service.set_deal_status(session, user, deal_id, if_match, status="active")
    response.headers["ETag"] = f'"{deal.version}"'
    return deal
