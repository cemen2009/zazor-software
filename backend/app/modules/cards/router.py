from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Response, status

from app.deps import CurrentUser, SessionDep, require
from app.modules.cards import service
from app.modules.cards.schemas import (
    BalanceUpdate,
    CardCreate,
    CardPatch,
    CardResponse,
    LimitGroupPatch,
    LimitGroupResponse,
)

router = APIRouter(prefix="/api/v1", tags=["cards"])
CardsReadUser = Annotated[CurrentUser, Depends(require("cards:read"))]
CardsWriteUser = Annotated[CurrentUser, Depends(require("cards:write"))]


@router.get("/cards", response_model=list[CardResponse])
async def list_cards(
    session: SessionDep,
    user: CardsReadUser,
    include_archived: Annotated[bool, Query(alias="includeArchived")] = False,
) -> list[CardResponse]:
    return await service.list_cards(session, user, include_archived)


@router.post("/cards", response_model=CardResponse, status_code=status.HTTP_201_CREATED)
async def create_card(
    body: CardCreate,
    response: Response,
    session: SessionDep,
    user: CardsWriteUser,
) -> CardResponse:
    card = await service.create_card(session, user, body)
    response.headers["ETag"] = f'"{card.version}"'
    return card


@router.get("/cards/{card_id}", response_model=CardResponse)
async def get_card(
    card_id: UUID,
    response: Response,
    session: SessionDep,
    user: CardsReadUser,
) -> CardResponse:
    card = await service.get_card(session, user, card_id)
    response.headers["ETag"] = f'"{card.version}"'
    return card


@router.patch("/cards/{card_id}", response_model=CardResponse)
async def patch_card(
    card_id: UUID,
    body: CardPatch,
    response: Response,
    session: SessionDep,
    user: CardsWriteUser,
    if_match: Annotated[str | None, Header(alias="If-Match")] = None,
) -> CardResponse:
    card = await service.patch_card(session, user, card_id, body, if_match)
    response.headers["ETag"] = f'"{card.version}"'
    return card


@router.delete("/cards/{card_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_card(
    card_id: UUID,
    session: SessionDep,
    user: CardsWriteUser,
    if_match: Annotated[str | None, Header(alias="If-Match")] = None,
) -> Response:
    await service.delete_card(session, user, card_id, if_match)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.put("/cards/{card_id}/balance", response_model=CardResponse)
async def set_card_balance(
    card_id: UUID,
    body: BalanceUpdate,
    response: Response,
    session: SessionDep,
    user: CardsWriteUser,
    if_match: Annotated[str | None, Header(alias="If-Match")] = None,
) -> CardResponse:
    card = await service.set_card_balance(session, user, card_id, body, if_match)
    response.headers["ETag"] = f'"{card.version}"'
    return card


@router.patch("/limit-groups/{group_id}", response_model=LimitGroupResponse)
async def patch_limit_group(
    group_id: UUID,
    body: LimitGroupPatch,
    response: Response,
    session: SessionDep,
    user: CardsWriteUser,
    if_match: Annotated[str | None, Header(alias="If-Match")] = None,
) -> LimitGroupResponse:
    group = await service.patch_limit_group(session, user, group_id, body, if_match)
    response.headers["ETag"] = f'"{group.version}"'
    return group
