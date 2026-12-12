from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

import httpx
import pytest
from sqlalchemy import select

from app.modules.cards.models import BalanceCheckpoint
from app.modules.deals.models import Deal, DealAllocation
from app.modules.settings.models import UserSettings


async def register_user(client: httpx.AsyncClient, email: str) -> tuple[str, str]:
    response = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "resource-test-password"},
    )
    assert response.status_code == 201
    return response.json()["user"]["id"], response.json()["accessToken"]


def card_payload(**changes: object) -> dict[str, object]:
    return {
        "bank": "monobank",
        "nickname": "Daily",
        "last4": "1234",
        "isFop": False,
        "dailyLimit": "1000.00",
        "monthlyLimit": "10000.00",
        "dailyOps": 10,
        "monthlyOps": 100,
        "warnPct": 70,
        "initialBalance": "500.00",
        **changes,
    }


@pytest.mark.asyncio
async def test_settings_are_created_for_new_users_and_round_trip(
    api_client: httpx.AsyncClient,
    api_app,
) -> None:
    user_id, access_token = await register_user(api_client, "settings-owner@example.test")
    async with api_app.state.session_factory() as session:
        row = await session.get(UserSettings, UUID(user_id))
    assert row is not None

    headers = {"Authorization": f"Bearer {access_token}"}
    current = await api_client.get("/api/v1/settings", headers=headers)
    assert current.status_code == 200
    assert current.json()["usdtRate"] == "41.650000"
    assert current.json()["turnoverMode"] == "out"

    updated = await api_client.put(
        "/api/v1/settings",
        headers=headers,
        json={
            "usdtRate": "42.125000",
            "startCapital": "1250.00",
            "turnoverMode": "both",
            "makerPct": "0.1200",
            "takerUsdt": "0.08000000",
            "platforms": ["Binance", "Bybit"],
            "theme": "dark",
        },
    )
    assert updated.status_code == 200
    assert updated.json()["usdtRate"] == "42.125000"
    assert updated.json()["startCapital"] == "1250.00"
    assert updated.json()["turnoverMode"] == "both"
    assert updated.json()["theme"] == "dark"


@pytest.mark.asyncio
async def test_cards_share_bank_limits_but_fop_gets_its_own_group(
    api_client: httpx.AsyncClient,
) -> None:
    _, access_token = await register_user(api_client, "cards-owner@example.test")
    headers = {"Authorization": f"Bearer {access_token}"}
    first = await api_client.post("/api/v1/cards", headers=headers, json=card_payload())
    second = await api_client.post(
        "/api/v1/cards",
        headers=headers,
        json=card_payload(bank="Monobank", last4="5678", dailyLimit="9999.00"),
    )
    fop = await api_client.post(
        "/api/v1/cards",
        headers=headers,
        json=card_payload(isFop=True, last4="9012"),
    )

    assert first.status_code == second.status_code == fop.status_code == 201
    first_body, second_body, fop_body = first.json(), second.json(), fop.json()
    assert first_body["bank"] == "Монобанк"
    assert first_body["limitGroup"]["kind"] == "bank"
    assert first_body["limitGroup"]["id"] == second_body["limitGroup"]["id"]
    assert second_body["limitGroup"]["dailyLimit"] == "1000.00"
    assert fop_body["limitGroup"]["kind"] == "fop"
    assert fop_body["limitGroup"]["id"] != first_body["limitGroup"]["id"]
    assert fop_body["balance"] == "500.00"
    assert fop_body["usage"] == {
        "day": {"turnover": "0.00", "ops": 0},
        "month": {"turnover": "0.00", "ops": 0},
        "tones": {"dayTurnover": "pos", "monthTurnover": "pos", "dayOps": "pos", "monthOps": "pos"},
    }
    assert fop_body["tone"] == "pos"
    assert "number" not in fop_body
    assert first.headers["ETag"] == '"1"'

    listed = await api_client.get("/api/v1/cards", headers=headers)
    assert listed.status_code == 200
    assert len(listed.json()) == 3


@pytest.mark.asyncio
async def test_full_card_number_is_rejected_not_stored(
    api_client: httpx.AsyncClient,
) -> None:
    _, access_token = await register_user(api_client, "no-number@example.test")
    response = await api_client.post(
        "/api/v1/cards",
        headers={"Authorization": f"Bearer {access_token}"},
        json=card_payload(number="4111111111111111"),
    )

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_card_and_group_updates_enforce_if_match_and_balance_checkpoints(
    api_client: httpx.AsyncClient,
    api_app,
) -> None:
    user_id, access_token = await register_user(api_client, "etag-owner@example.test")
    headers = {"Authorization": f"Bearer {access_token}"}
    created = await api_client.post("/api/v1/cards", headers=headers, json=card_payload())
    card_id = created.json()["id"]
    group_id = created.json()["limitGroup"]["id"]

    missing_etag = await api_client.patch(
        f"/api/v1/cards/{card_id}",
        headers=headers,
        json={"notes": "updated"},
    )
    stale_etag = await api_client.patch(
        f"/api/v1/cards/{card_id}",
        headers={**headers, "If-Match": '"99"'},
        json={"notes": "updated"},
    )
    updated = await api_client.patch(
        f"/api/v1/cards/{card_id}",
        headers={**headers, "If-Match": created.headers["ETag"]},
        json={"notes": "updated"},
    )
    assert missing_etag.status_code == 428
    assert stale_etag.status_code == 412
    assert updated.status_code == 200
    assert updated.json()["notes"] == "updated"
    assert updated.headers["ETag"] == '"2"'

    missing_group_etag = await api_client.patch(
        f"/api/v1/limit-groups/{group_id}",
        headers=headers,
        json={"warnPct": 80},
    )
    stale_group_etag = await api_client.patch(
        f"/api/v1/limit-groups/{group_id}",
        headers={**headers, "If-Match": '"5"'},
        json={"warnPct": 80},
    )
    updated_group = await api_client.patch(
        f"/api/v1/limit-groups/{group_id}",
        headers={**headers, "If-Match": '"1"'},
        json={"warnPct": 80},
    )
    assert missing_group_etag.status_code == 428
    assert stale_group_etag.status_code == 412
    assert updated_group.status_code == 200
    assert updated_group.json()["warnPct"] == 80
    assert updated_group.headers["ETag"] == '"2"'

    checkpoint = await api_client.put(
        f"/api/v1/cards/{card_id}/balance",
        headers={**headers, "If-Match": updated.headers["ETag"]},
        json={"amount": "1234.56"},
    )
    assert checkpoint.status_code == 200
    assert checkpoint.headers["ETag"] == '"3"'
    async with api_app.state.session_factory() as session:
        card_checkpoint = await session.scalar(
            select(BalanceCheckpoint).where(
                BalanceCheckpoint.owner_id == UUID(user_id),
                BalanceCheckpoint.card_id == UUID(card_id),
            )
        )
    assert card_checkpoint is not None
    assert card_checkpoint.amount == Decimal("500.00")


@pytest.mark.asyncio
async def test_card_reads_are_owner_scoped_and_archive_filter_is_respected(
    api_client: httpx.AsyncClient,
) -> None:
    _, owner_token = await register_user(api_client, "owner-a@example.test")
    _, other_token = await register_user(api_client, "owner-b@example.test")
    owner_headers = {"Authorization": f"Bearer {owner_token}"}
    other_headers = {"Authorization": f"Bearer {other_token}"}
    created = await api_client.post(
        "/api/v1/cards",
        headers=owner_headers,
        json=card_payload(),
    )
    card_id = created.json()["id"]

    cross_tenant = await api_client.get(f"/api/v1/cards/{card_id}", headers=other_headers)
    cross_group = await api_client.patch(
        f"/api/v1/limit-groups/{created.json()['limitGroup']['id']}",
        headers={**other_headers, "If-Match": '"1"'},
        json={"warnPct": 90},
    )
    archived = await api_client.patch(
        f"/api/v1/cards/{card_id}",
        headers={**owner_headers, "If-Match": created.headers["ETag"]},
        json={"status": "archived"},
    )
    active_list = await api_client.get("/api/v1/cards", headers=owner_headers)
    archived_list = await api_client.get(
        "/api/v1/cards?includeArchived=true",
        headers=owner_headers,
    )

    assert cross_tenant.status_code == cross_group.status_code == 404
    assert archived.status_code == 200
    assert all(card["id"] != card_id for card in active_list.json())
    assert any(card["id"] == card_id for card in archived_list.json())


@pytest.mark.asyncio
async def test_delete_is_allowed_without_allocations_and_conflicts_with_deal_history(
    api_client: httpx.AsyncClient,
    api_app,
) -> None:
    user_id, access_token = await register_user(api_client, "delete-owner@example.test")
    headers = {"Authorization": f"Bearer {access_token}"}
    unused = await api_client.post("/api/v1/cards", headers=headers, json=card_payload())
    deleted = await api_client.delete(
        f"/api/v1/cards/{unused.json()['id']}",
        headers={**headers, "If-Match": unused.headers["ETag"]},
    )
    assert deleted.status_code == 204

    historical = await api_client.post(
        "/api/v1/cards",
        headers=headers,
        json=card_payload(bank="PrivatBank", last4="9876"),
    )
    async with api_app.state.session_factory() as session:
        deal = Deal(
            owner_id=UUID(user_id),
            ts=datetime.now(UTC),
            platform="Binance",
            direction="sell",
            uah_amount=Decimal("100"),
            price=Decimal("40"),
            ex_fee_mode="none",
            settlement="cards",
        )
        session.add(deal)
        await session.flush()
        session.add(
            DealAllocation(
                deal_id=deal.id,
                owner_id=UUID(user_id),
                card_id=UUID(historical.json()["id"]),
                amount=Decimal("100"),
                fee=Decimal("0"),
            )
        )
        await session.commit()
    conflict = await api_client.delete(
        f"/api/v1/cards/{historical.json()['id']}",
        headers={**headers, "If-Match": historical.headers["ETag"]},
    )

    assert conflict.status_code == 409
