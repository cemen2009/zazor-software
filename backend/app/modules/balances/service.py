from decimal import Decimal
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.deps import CurrentUser
from app.domain.money import money_context, quantize, quantize_uah
from app.errors import BadRequestError
from app.modules.balances import repo
from app.modules.balances.schemas import (
    BalancesResponse,
    CardBalanceResponse,
    ExchangeBalanceResponse,
    ExchangeBalanceUpdate,
)
from app.modules.settings.repo import get_or_create_settings

ZERO = Decimal("0")
USDT_DISPLAY = Decimal("0.000001")
VISIBLE_USDT = Decimal("0.000001")


async def card_balances(
    session: AsyncSession,
    owner_id: UUID,
    card_ids: set[UUID],
) -> dict[UUID, Decimal]:
    return await repo.card_balances(session, owner_id, card_ids)


async def get_balances(session: AsyncSession, user: CurrentUser) -> BalancesResponse:
    settings = await get_or_create_settings(session, user.id)
    cards = [card for card in await repo.list_cards(session, user.id) if card.status != "archived"]
    balances = await repo.card_balances(session, user.id, {card.id for card in cards})
    exchanges = await repo.exchange_balances(session, user.id)
    platforms = list(dict.fromkeys([*settings.platforms, *exchanges.keys()]))
    with money_context():
        per_exchange = [
            (platform, exchanges.get(platform, ZERO))
            for platform in platforms
            if abs(exchanges.get(platform, ZERO)) > VISIBLE_USDT
        ]
        on_cards = sum((balances.get(card.id, ZERO) for card in cards), ZERO)
        frozen = sum((card.frozen_amount for card in cards), ZERO)
        exchange_usdt = sum((usdt for _, usdt in per_exchange), ZERO)
        on_exchanges = exchange_usdt * settings.usdt_rate
        total = on_cards + frozen + on_exchanges
    return BalancesResponse(
        cards=[
            CardBalanceResponse(
                card_id=card.id,
                balance=quantize_uah(balances.get(card.id, ZERO)),
                frozen=card.frozen_amount,
            )
            for card in cards
        ],
        exchanges=[
            ExchangeBalanceResponse(platform=platform, usdt=quantize(usdt, USDT_DISPLAY))
            for platform, usdt in per_exchange
        ],
        on_cards=quantize_uah(on_cards),
        frozen=quantize_uah(frozen),
        exchange_usdt=quantize(exchange_usdt, USDT_DISPLAY),
        on_exchanges=quantize_uah(on_exchanges),
        total=quantize_uah(total),
        usdt_rate=settings.usdt_rate,
        start_capital=settings.start_capital,
    )


async def set_exchange_balance(
    session: AsyncSession,
    user: CurrentUser,
    platform: str,
    body: ExchangeBalanceUpdate,
) -> BalancesResponse:
    name = platform.strip()
    if not name or len(name) > 120:
        raise BadRequestError("invalid_platform", "Platform name is invalid")
    await repo.add_exchange_checkpoint(session, user.id, name, body.usdt)
    await session.commit()
    return await get_balances(session, user)
