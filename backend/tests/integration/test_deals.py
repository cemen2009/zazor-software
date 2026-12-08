from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

import httpx
import pytest
from sqlalchemy import func, select

from app.modules.deals.models import Deal


def deal_payload(**changes: object) -> dict[str, object]:
    return {
        "ts": datetime.now(UTC).replace(microsecond=0).isoformat(),
        "platform": "Binance",
        "direction": "sell",
        "uahAmount": "1000.00",
        "price": "25.000000",
        "exFeeMode": "none",
        "exFeeCustom": "0",
        "exFeeCustomUnit": "pct",
        "settlement": "transit",
        "allocations": [],
        "counterparty": "Counterparty",
        "memo": "Deal memo",
        **changes,
    }


async def create_card(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    *,
    bank: str = "Monobank",
    last4: str = "1234",
) -> httpx.Response:
    return await client.post(
        "/api/v1/cards",
        headers=headers,
        json={
            "bank": bank,
            "last4": last4,
            "isFop": False,
            "dailyLimit": "10000.00",
            "monthlyLimit": "100000.00",
            "dailyOps": 100,
            "monthlyOps": 1000,
            "initialBalance": "500.00",
        },
    )


async def register(client: httpx.AsyncClient, email: str) -> tuple[str, dict[str, str]]:
    response = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "deal-test-password"},
    )
    assert response.status_code == 201
    user_id = response.json()["user"]["id"]
    return user_id, {"Authorization": f"Bearer {response.json()['accessToken']}"}


@pytest.mark.asyncio
async def test_preview_uses_server_fees_and_create_is_idempotent(
    api_client: httpx.AsyncClient,
    api_app,
) -> None:
    user_id, headers = await register(api_client, "deal-create@example.test")
    card = await create_card(api_client, headers)
    payload = deal_payload(
        settlement="cards",
        exFeeMode="maker",
        allocations=[{"cardId": card.json()["id"], "amount": "1000.00", "fee": "5.00"}],
    )

    preview = await api_client.post("/api/v1/deals/preview", headers=headers, json=payload)
    async with api_app.state.session_factory() as session:
        count_after_preview = await session.scalar(
            select(func.count(Deal.id)).where(Deal.owner_id == UUID(user_id))
        )
    assert preview.status_code == 200
    assert preview.json()["qtyUsdt"] == "40"
    assert Decimal(preview.json()["qtyUsdt"]) == Decimal("40")
    assert Decimal(preview.json()["exFeeUsdt"]) == Decimal("0.032")
    assert Decimal(preview.json()["bankFees"]) == Decimal("5")
    assert Decimal(preview.json()["usdtNet"]) == Decimal("40.032")
    assert Decimal(preview.json()["uahNet"]) == Decimal("995")
    assert preview.json()["warnings"] == []
    assert count_after_preview == 0

    created = await api_client.post(
        "/api/v1/deals",
        headers={**headers, "Idempotency-Key": "same-request"},
        json=payload,
    )
    repeated = await api_client.post(
        "/api/v1/deals",
        headers={**headers, "Idempotency-Key": "same-request"},
        json=payload,
    )
    different = await api_client.post(
        "/api/v1/deals",
        headers={**headers, "Idempotency-Key": "same-request"},
        json={**payload, "memo": "different body"},
    )
    assert created.status_code == repeated.status_code == 201
    assert created.json()["id"] == repeated.json()["id"]
    assert Decimal(created.json()["exFeeUsdt"]) == Decimal("0.032")
    assert different.status_code == 422
    assert different.json()["code"] == "idempotency_key_reuse"


@pytest.mark.asyncio
async def test_deal_validation_rejects_mismatches_archived_foreign_and_invalid_buy_fees(
    api_client: httpx.AsyncClient,
) -> None:
    _, owner_headers = await register(api_client, "deal-validation-owner@example.test")
    _, other_headers = await register(api_client, "deal-validation-other@example.test")
    owner_card = await create_card(api_client, owner_headers)
    foreign_card = await create_card(api_client, other_headers, bank="PrivatBank", last4="5678")
    archived_card = await create_card(api_client, owner_headers, bank="PrivatBank", last4="9012")
    archived = await api_client.patch(
        f"/api/v1/cards/{archived_card.json()['id']}",
        headers={**owner_headers, "If-Match": archived_card.headers["ETag"]},
        json={"status": "archived"},
    )
    assert archived.status_code == 200

    mismatch = await api_client.post(
        "/api/v1/deals",
        headers=owner_headers,
        json=deal_payload(
            settlement="cards",
            allocations=[{"cardId": owner_card.json()["id"], "amount": "999.00", "fee": "0.00"}],
        ),
    )
    foreign = await api_client.post(
        "/api/v1/deals",
        headers=owner_headers,
        json=deal_payload(
            settlement="cards",
            allocations=[{"cardId": foreign_card.json()["id"], "amount": "1000.00", "fee": "0.00"}],
        ),
    )
    archived_use = await api_client.post(
        "/api/v1/deals",
        headers=owner_headers,
        json=deal_payload(
            settlement="cards",
            allocations=[
                {"cardId": archived_card.json()["id"], "amount": "1000.00", "fee": "0.00"}
            ],
        ),
    )
    transit_allocations = await api_client.post(
        "/api/v1/deals",
        headers=owner_headers,
        json=deal_payload(
            settlement="transit",
            allocations=[{"cardId": owner_card.json()["id"], "amount": "1000.00", "fee": "0.00"}],
        ),
    )
    missing_allocations = await api_client.post(
        "/api/v1/deals",
        headers=owner_headers,
        json=deal_payload(settlement="cards"),
    )
    buy_fee = await api_client.post(
        "/api/v1/deals",
        headers=owner_headers,
        json=deal_payload(
            direction="buy",
            exFeeMode="custom",
            exFeeCustom="40",
            exFeeCustomUnit="usdt",
        ),
    )

    assert mismatch.status_code == 422
    assert foreign.status_code == 404
    assert archived_use.status_code == 422
    assert transit_allocations.status_code == 422
    assert missing_allocations.status_code == 422
    assert buy_fee.status_code == 422


@pytest.mark.asyncio
async def test_patch_uses_etag_and_keeps_posted_at_immutable(
    api_client: httpx.AsyncClient,
) -> None:
    _, headers = await register(api_client, "deal-patch@example.test")
    created = await api_client.post("/api/v1/deals", headers=headers, json=deal_payload())
    deal_id = created.json()["id"]
    posted_at = created.json()["postedAt"]

    missing = await api_client.patch(
        f"/api/v1/deals/{deal_id}",
        headers=headers,
        json={"memo": "changed"},
    )
    stale = await api_client.patch(
        f"/api/v1/deals/{deal_id}",
        headers={**headers, "If-Match": '"8"'},
        json={"memo": "changed"},
    )
    attempted_posted_at_change = await api_client.patch(
        f"/api/v1/deals/{deal_id}",
        headers={**headers, "If-Match": created.headers["ETag"]},
        json={"memo": "changed", "postedAt": "2000-01-01T00:00:00Z"},
    )
    updated = await api_client.patch(
        f"/api/v1/deals/{deal_id}",
        headers={**headers, "If-Match": created.headers["ETag"]},
        json={"memo": "changed"},
    )

    assert missing.status_code == 428
    assert stale.status_code == 412
    assert attempted_posted_at_change.status_code == 422
    assert updated.status_code == 200
    assert updated.json()["memo"] == "changed"
    assert updated.json()["postedAt"] == posted_at
    assert updated.headers["ETag"] == '"2"'


@pytest.mark.asyncio
async def test_void_restore_visibility_and_cursor_filters(
    api_client: httpx.AsyncClient,
) -> None:
    _, headers = await register(api_client, "deal-list@example.test")
    first = await api_client.post(
        "/api/v1/deals",
        headers=headers,
        json=deal_payload(ts="2026-01-01T10:00:00Z", counterparty="Alpha"),
    )
    second = await api_client.post(
        "/api/v1/deals",
        headers=headers,
        json=deal_payload(
            ts="2026-01-02T10:00:00Z",
            direction="buy",
            platform="Bybit",
            counterparty="Beta",
        ),
    )
    third = await api_client.post(
        "/api/v1/deals",
        headers=headers,
        json=deal_payload(ts="2026-01-03T10:00:00Z", counterparty="Gamma"),
    )
    page_one = await api_client.get("/api/v1/deals?limit=2", headers=headers)
    cursor = page_one.json()["nextCursor"]
    page_two = await api_client.get(
        f"/api/v1/deals?limit=2&cursor={cursor}",
        headers=headers,
    )
    filtered = await api_client.get(
        "/api/v1/deals?platform=Bybit&direction=buy&q=Beta",
        headers=headers,
    )
    voided = await api_client.post(
        f"/api/v1/deals/{third.json()['id']}/void",
        headers={**headers, "If-Match": third.headers["ETag"]},
    )
    hidden = await api_client.get(
        "/api/v1/deals?platform=Binance",
        headers=headers,
    )
    include_voided = await api_client.get(
        "/api/v1/deals?includeVoided=true&platform=Binance",
        headers=headers,
    )
    restored = await api_client.post(
        f"/api/v1/deals/{third.json()['id']}/restore",
        headers={**headers, "If-Match": voided.headers["ETag"]},
    )

    assert first.status_code == second.status_code == third.status_code == 201
    assert page_one.status_code == page_two.status_code == 200
    assert len(page_one.json()["items"]) == 2
    assert len(page_two.json()["items"]) == 1
    assert {item["id"] for item in page_one.json()["items"]}.isdisjoint(
        {item["id"] for item in page_two.json()["items"]}
    )
    assert filtered.json()["items"][0]["id"] == second.json()["id"]
    assert voided.json()["status"] == "void"
    assert third.json()["id"] not in {item["id"] for item in hidden.json()["items"]}
    assert third.json()["id"] in {item["id"] for item in include_voided.json()["items"]}
    assert restored.json()["status"] == "active"
