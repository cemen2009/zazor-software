from typing import Annotated

from fastapi import APIRouter, Depends

from app.deps import CurrentUser, SessionDep, require
from app.modules.balances import service
from app.modules.balances.schemas import BalancesResponse, ExchangeBalanceUpdate

router = APIRouter(prefix="/api/v1/balances", tags=["balances"])


@router.get("", response_model=BalancesResponse)
async def get_balances(
    session: SessionDep,
    user: Annotated[CurrentUser, Depends(require("cards:read"))],
) -> BalancesResponse:
    return await service.get_balances(session, user)


@router.put("/exchanges/{platform}", response_model=BalancesResponse)
async def set_exchange_balance(
    platform: str,
    body: ExchangeBalanceUpdate,
    session: SessionDep,
    user: Annotated[CurrentUser, Depends(require("settings:write"))],
) -> BalancesResponse:
    return await service.set_exchange_balance(session, user, platform, body)
