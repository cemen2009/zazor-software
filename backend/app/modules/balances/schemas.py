from uuid import UUID

from pydantic import Field

from app.modules.settings.schemas import CamelModel, DecimalOut, DecimalString


class CardBalanceResponse(CamelModel):
    card_id: UUID
    balance: DecimalOut
    frozen: DecimalOut


class ExchangeBalanceResponse(CamelModel):
    platform: str
    usdt: DecimalOut


class BalancesResponse(CamelModel):
    cards: list[CardBalanceResponse]
    exchanges: list[ExchangeBalanceResponse]
    on_cards: DecimalOut
    frozen: DecimalOut
    exchange_usdt: DecimalOut
    on_exchanges: DecimalOut
    total: DecimalOut
    usdt_rate: DecimalOut
    start_capital: DecimalOut


class ExchangeBalanceUpdate(CamelModel):
    usdt: DecimalString = Field()
