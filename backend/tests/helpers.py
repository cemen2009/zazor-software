"""Shared HTTP helpers for integration tests (new tests from T2.5 on)."""

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import uuid4

import httpx

PASSWORD = "helper-test-password"


class Api:
    """Thin authenticated client wrapper for one freshly registered user."""

    def __init__(self, client: httpx.AsyncClient, user_id: str, token: str) -> None:
        self.client = client
        self.user_id = user_id
        self.headers = {"Authorization": f"Bearer {token}"}

    @classmethod
    async def register(cls, client: httpx.AsyncClient, prefix: str = "user") -> "Api":
        response = await client.post(
            "/api/v1/auth/register",
            json={"email": f"{prefix}-{uuid4().hex[:12]}@example.test", "password": PASSWORD},
        )
        assert response.status_code == 201, response.text
        body = response.json()
        return cls(client, body["user"]["id"], body["accessToken"])

    async def get(self, path: str, **params: Any) -> httpx.Response:
        return await self.client.get(path, headers=self.headers, params=params or None)

    async def send(
        self,
        method: str,
        path: str,
        json: Any = None,
        headers: dict[str, str] | None = None,
        **params: Any,
    ) -> httpx.Response:
        return await self.client.request(
            method,
            path,
            json=json,
            headers={**self.headers, **(headers or {})},
            params=params or None,
        )

    async def set_settings(self, **changes: Any) -> dict[str, Any]:
        current = (await self.get("/api/v1/settings")).json()
        response = await self.send("PUT", "/api/v1/settings", {**current, **changes})
        assert response.status_code == 200, response.text
        result: dict[str, Any] = response.json()
        return result

    async def create_card(self, **changes: Any) -> dict[str, Any]:
        payload = {
            "bank": "Monobank",
            "last4": uuid4().hex[:4].upper(),
            "isFop": False,
            "dailyLimit": "10000.00",
            "monthlyLimit": "100000.00",
            "dailyOps": 10,
            "monthlyOps": 100,
            "initialBalance": "0.00",
            **changes,
        }
        response = await self.send("POST", "/api/v1/cards", payload)
        assert response.status_code == 201, response.text
        result: dict[str, Any] = response.json()
        return result

    async def create_deal(
        self,
        *,
        allocations: list[tuple[str, str] | tuple[str, str, str]] | None = None,
        **changes: Any,
    ) -> dict[str, Any]:
        response = await self.send("POST", "/api/v1/deals", deal_payload(allocations, **changes))
        assert response.status_code == 201, response.text
        result: dict[str, Any] = response.json()
        return result


def deal_payload(
    allocations: list[tuple[str, str] | tuple[str, str, str]] | None = None,
    **changes: Any,
) -> dict[str, Any]:
    rows = [
        {"cardId": row[0], "amount": row[1], "fee": row[2] if len(row) > 2 else "0"}
        for row in allocations or []
    ]
    payload: dict[str, Any] = {
        "ts": datetime.now(UTC).replace(microsecond=0).isoformat(),
        "platform": "Binance",
        "direction": "sell",
        "uahAmount": "1000.00",
        "price": "40.000000",
        "exFeeMode": "none",
        "settlement": "cards" if rows else "transit",
        "allocations": rows,
    }
    if rows and "uahAmount" not in changes:
        total = sum((Decimal(row["amount"]) for row in rows), Decimal("0"))
        payload["uahAmount"] = f"{total:.2f}"
    payload.update(changes)
    return payload
