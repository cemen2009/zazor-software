"""T2.6 — card/exchange balances and capital (DESIGN §8.6)."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

import httpx
import pytest
from fastapi import FastAPI

from app.modules.warmup.models import Expense
from tests.helpers import Api


async def card_balance(api: Api, card_id: str) -> str:
    response = await api.get(f"/api/v1/cards/{card_id}")
    assert response.status_code == 200
    balance: str = response.json()["balance"]
    return balance


async def set_card_balance(api: Api, card_id: str, amount: str) -> dict[str, Any]:
    current = await api.get(f"/api/v1/cards/{card_id}")
    response = await api.send(
        "PUT",
        f"/api/v1/cards/{card_id}/balance",
        {"amount": amount},
        headers={"If-Match": current.headers["ETag"]},
    )
    assert response.status_code == 200, response.text
    result: dict[str, Any] = response.json()
    return result


async def void(api: Api, deal: dict[str, Any]) -> None:
    current = await api.get(f"/api/v1/deals/{deal['id']}")
    response = await api.send(
        "POST",
        f"/api/v1/deals/{deal['id']}/void",
        headers={"If-Match": current.headers["ETag"]},
    )
    assert response.status_code == 200, response.text


@pytest.mark.asyncio
async def test_card_balance_counts_only_deals_posted_after_latest_checkpoint(
    api_client: httpx.AsyncClient,
) -> None:
    api = await Api.register(api_client, "bal-card")
    card = await api.create_card(initialBalance="1000.00")
    assert card["balance"] == "1000.00"

    old_sell = await api.create_deal(allocations=[(card["id"], "300.00", "3.00")])
    assert await card_balance(api, card["id"]) == "1297.00"
    old_buy = await api.create_deal(direction="buy", allocations=[(card["id"], "100.00", "1.00")])
    assert await card_balance(api, card["id"]) == "1196.00"

    # Reconcile with the bank: everything entered so far is already reflected.
    assert (await set_card_balance(api, card["id"], "5000.00"))["balance"] == "5000.00"

    # Voiding / editing deals posted BEFORE the checkpoint does not move the balance.
    await void(api, old_sell)
    patched = await api.send(
        "PATCH",
        f"/api/v1/deals/{old_buy['id']}",
        {
            "uahAmount": "50.00",
            "allocations": [{"cardId": card["id"], "amount": "50.00", "fee": "0"}],
        },
        headers={"If-Match": '"1"'},
    )
    assert patched.status_code == 200
    assert await card_balance(api, card["id"]) == "5000.00"

    # Deals posted AFTER the checkpoint do, even when their trade date is older.
    backdated = await api.create_deal(
        ts="2020-01-01T00:00:00Z", allocations=[(card["id"], "200.00", "0")]
    )
    assert await card_balance(api, card["id"]) == "5200.00"
    await void(api, backdated)
    assert await card_balance(api, card["id"]) == "5000.00"

    # Transit deals never touch card balances.
    await api.create_deal()
    assert await card_balance(api, card["id"]) == "5000.00"


@pytest.mark.asyncio
async def test_expenses_reduce_balance_by_posted_at(
    api_client: httpx.AsyncClient,
    api_app: FastAPI,
) -> None:
    api = await Api.register(api_client, "bal-expense")
    card = await api.create_card(initialBalance="1000.00")
    owner = UUID(api.user_id)
    async with api_app.state.session_factory() as session:
        session.add_all(
            [
                # Posted before the checkpoint (even though the date is "today") → ignored.
                Expense(
                    owner_id=owner,
                    date=date.today(),
                    bank="Монобанк",
                    card_id=UUID(card["id"]),
                    category="retail",
                    amount=Decimal("40.00"),
                    posted_at=datetime.now(UTC) - timedelta(hours=1),
                ),
                # Posted later but dated in the past → counted (§8.9 item 5).
                Expense(
                    owner_id=owner,
                    date=date(2020, 1, 1),
                    bank="Монобанк",
                    card_id=UUID(card["id"]),
                    category="utility",
                    amount=Decimal("15.50"),
                    posted_at=datetime.now(UTC) + timedelta(seconds=1),
                ),
            ]
        )
        await session.commit()

    assert await card_balance(api, card["id"]) == "984.50"


@pytest.mark.asyncio
async def test_exchange_balances_and_capital(api_client: httpx.AsyncClient) -> None:
    api = await Api.register(api_client, "bal-capital")
    await api.set_settings(usdtRate="40.000000", platforms=["Binance", "Bybit"])
    active = await api.create_card(initialBalance="1000.00", frozenAmount="100.00")
    frozen_only = await api.create_card(
        bank="ПриватБанк", initialBalance="0.00", status="blocked", frozenAmount="250.00"
    )
    archived = await api.create_card(bank="Sense Bank", initialBalance="7777.00")
    response = await api.send(
        "PATCH",
        f"/api/v1/cards/{archived['id']}",
        {"status": "archived"},
        headers={"If-Match": '"1"'},
    )
    assert response.status_code == 200

    checkpoint = await api.send("PUT", "/api/v1/balances/exchanges/Binance", {"usdt": "100"})
    assert checkpoint.status_code == 200, checkpoint.text
    # Sell 400 UAH at 40 → 10 USDT leaves the exchange (+0.1 maker fee 1%).
    await api.set_settings(makerPct="1.0000")
    await api.create_deal(
        platform="Binance",
        exFeeMode="maker",
        uahAmount="400.00",
        allocations=[(active["id"], "400.00")],
    )
    # Buy on Bybit (no checkpoint): +5 USDT.
    await api.create_deal(platform="Bybit", direction="buy", uahAmount="200.00")

    body = (await api.get("/api/v1/balances")).json()
    exchanges = {row["platform"]: row["usdt"] for row in body["exchanges"]}
    assert exchanges == {"Binance": "89.900000", "Bybit": "5.000000"}
    cards = {row["cardId"]: row for row in body["cards"]}
    assert set(cards) == {active["id"], frozen_only["id"]}
    assert cards[active["id"]]["balance"] == "1400.00"
    assert body["onCards"] == "1400.00"
    assert body["frozen"] == "350.00"
    assert body["exchangeUsdt"] == "94.900000"
    assert body["onExchanges"] == "3796.00"
    assert body["total"] == "5546.00"

    # A new exchange checkpoint resets the platform; earlier deals no longer count.
    reset = await api.send("PUT", "/api/v1/balances/exchanges/Bybit", {"usdt": "0"})
    assert {row["platform"] for row in reset.json()["exchanges"]} == {"Binance"}


@pytest.mark.asyncio
async def test_balances_are_owner_scoped(api_client: httpx.AsyncClient) -> None:
    owner = await Api.register(api_client, "bal-owner")
    other = await Api.register(api_client, "bal-other")
    await owner.create_card(initialBalance="123.00")
    await owner.send("PUT", "/api/v1/balances/exchanges/Binance", {"usdt": "5"})
    body = (await other.get("/api/v1/balances")).json()
    assert body["cards"] == [] and body["exchanges"] == [] and body["total"] == "0.00"
