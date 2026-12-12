"""T2.11 — export (zazor-export-v2) and legacy import."""

import json
from pathlib import Path
from typing import Any
from uuid import UUID

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import func, select

from app.modules.audit.models import AuditLog
from app.modules.cards.models import Card
from app.modules.imports import service as import_service
from tests.helpers import Api

LEGACY: dict[str, Any] = {
    "cards": [
        {
            "id": "c1",
            "bank": "monobank",
            "nickname": "Black",
            "number": "4441111122224412",
            "last4": "",
            "isFop": False,
            "status": "active",
            "blockReason": "",
            "balanceBase": 1000,
            "balanceSetAt": "2025-01-01T08:00:00.000Z",
            "frozen": 50,
            "frozenReason": "order",
            "dailyLimit": 30000,
            "monthlyLimit": 100000,
            "dailyOps": 10,
            "monthlyOps": 40,
            "maxSingle": None,
            "defaultFeePct": 0.5,
            "warnPct": 70,
            "notes": "",
            "createdAt": "2024-12-01T08:00:00.000Z",
        },
        {
            "id": "c2",
            "bank": "Монобанк",
            "last4": "7777",
            "isFop": False,
            "status": "archived",
            "balanceBase": 0,
            "balanceSetAt": "2025-01-01T08:00:00.000Z",
            "dailyLimit": 1,
            "monthlyLimit": 1,
            "dailyOps": 1,
            "monthlyOps": 1,
        },
        {
            "id": "f1",
            "bank": "Монобанк",
            "number": "UA403220010000026002330005520",
            "isFop": True,
            "balanceBase": 200,
            "balanceSetAt": "2025-01-01T08:00:00.000Z",
            "dailyLimit": 5000,
            "monthlyLimit": 50000,
            "dailyOps": 5,
            "monthlyOps": 50,
        },
    ],
    "deals": [
        {
            "id": "d1",
            "ts": "2025-01-02T10:00:00.000Z",
            "platform": "Binance",
            "direction": "sell",
            "uah": 1000.5,
            "price": 41.1,
            "exFeeMode": "maker",
            "exFeeCustom": 0,
            "exFeeCustomUnit": "pct",
            "exFee": 0.0194,
            "settlement": "cards",
            "allocations": [{"cardId": "c1", "amount": 1000.5, "fee": 5}],
            "counterparty": "Ivan",
            "memo": "",
            "createdAt": "2025-01-02T10:05:00.000Z",
        },
        {
            "id": "d2",
            "ts": "2025-01-02T11:00:00.000Z",
            "platform": "Binance",
            "direction": "buy",
            "uah": 800,
            "price": 40.9,
            "exFeeMode": "none",
            "exFee": 0,
            "settlement": "transit",
            "allocations": [],
        },
        {
            "id": "bad-sum",
            "ts": "2025-01-02T12:00:00.000Z",
            "platform": "Binance",
            "direction": "sell",
            "uah": 500,
            "price": 41,
            "settlement": "cards",
            "allocations": [{"cardId": "c1", "amount": 400, "fee": 0}],
        },
        {
            "id": "bad-card",
            "ts": "2025-01-02T12:00:00.000Z",
            "platform": "Binance",
            "direction": "sell",
            "uah": 500,
            "price": 41,
            "settlement": "cards",
            "allocations": [{"cardId": "nope", "amount": 500, "fee": 0}],
        },
    ],
    "expenses": [
        {
            "id": "e1",
            "date": "2025-01-02",
            "cardId": "c1",
            "category": "retail",
            "amount": 30,
            "note": "АТБ",
        }
    ],
    "plans": {"2025-01-03|c1": {"amount": 5000}, "2025-01-03|ghost": {"amount": 1}},
    "warmNotes": {"2025-01-02": "Призначення"},
    "settings": {
        "usdtRate": 41.2,
        "startCapital": 1000,
        "turnoverMode": "out",
        "makerPct": 0.08,
        "takerUsdt": 0.07,
        "platforms": ["Binance", "Bybit"],
        "exchangeBalances": {"Binance": {"base": 100, "setAt": "2025-01-01T08:00:00.000Z"}},
        "theme": "dark",
    },
}


async def do_import(api: Api, payload: Any, **params: Any) -> httpx.Response:
    return await api.client.post(
        "/api/v1/import/legacy",
        content=payload if isinstance(payload, bytes) else json.dumps(payload).encode(),
        headers={**api.headers, "Content-Type": "application/json"},
        params=params or None,
    )


async def snapshot(api: Api) -> dict[str, Any]:
    stats = (await api.get("/api/v1/stats", period="all")).json()["current"]
    balances = (await api.get("/api/v1/balances")).json()
    cards = (await api.get("/api/v1/cards", includeArchived="true")).json()
    return {
        "stats": stats,
        "balances": {k: v for k, v in balances.items() if k != "cards"},
        "cardBalances": sorted(c["balance"] for c in balances["cards"]),
        "cards": sorted((c["bank"], c["last4"], c["status"], c["balance"]) for c in cards),
    }


@pytest.mark.asyncio
async def test_legacy_import_maps_entities_and_reports_skips(
    api_client: httpx.AsyncClient, api_app: FastAPI
) -> None:
    api = await Api.register(api_client, "import-legacy")
    dry = await do_import(api, LEGACY, dryRun="true")
    assert dry.status_code == 200, dry.text
    report = dry.json()
    assert (report["cards"], report["deals"], report["expenses"], report["plans"]) == (3, 2, 1, 1)
    assert {(s["entity"], s["id"]) for s in report["skipped"]} == {
        ("deal", "bad-sum"),
        ("deal", "bad-card"),
        ("plan", "2025-01-03|ghost"),
    }
    assert (await api.get("/api/v1/cards")).json() == []

    real = await do_import(api, LEGACY)
    assert real.status_code == 200, real.text
    cards = {c["last4"]: c for c in (await api.get("/api/v1/cards", includeArchived="true")).json()}
    assert set(cards) == {"4412", "7777", "5520"}
    # Bank cards share one group whose limits come from the first non-archived card.
    assert cards["4412"]["limitGroup"]["id"] == cards["7777"]["limitGroup"]["id"]
    assert cards["4412"]["limitGroup"]["dailyLimit"] == "30000.00"
    assert cards["5520"]["limitGroup"]["kind"] == "fop"
    assert cards["4412"]["bank"] == "Монобанк"
    # 1000 + (1000.50 − 5) sell flow − 30 expense (posted end of its day, after checkpoint).
    assert cards["4412"]["balance"] == "1965.50"
    body = json.dumps((await api.get("/api/v1/export")).json())
    assert "4441111122224412" not in body and "UA4032200100" not in body
    deals = (await api.get("/api/v1/deals")).json()["items"]
    sell = next(d for d in deals if d["direction"] == "sell")
    assert sell["exFeeUsdt"] == "0.0194000000"
    assert sell["postedAt"].startswith("2025-01-02T10:05")
    settings = (await api.get("/api/v1/settings")).json()
    assert settings["theme"] == "dark" and settings["usdtRate"] == "41.200000"
    exchanges = (await api.get("/api/v1/balances")).json()["exchanges"]
    assert exchanges[0]["platform"] == "Binance"

    async with api_app.state.session_factory() as session:
        events = await session.scalar(
            select(func.count(AuditLog.id)).where(
                AuditLog.actor_user_id == UUID(api.user_id), AuditLog.action == "import.legacy"
            )
        )
    assert events == 1

    # Existing data requires replace=true; replace is transactional and swaps the data.
    conflict = await do_import(api, LEGACY)
    assert conflict.status_code == 409
    replaced = await do_import(api, {"cards": [], "settings": {"theme": "light"}}, replace="true")
    assert replaced.status_code == 200 and replaced.json()["replaced"] is True
    assert (await api.get("/api/v1/cards", includeArchived="true")).json() == []


@pytest.mark.asyncio
async def test_round_trip_export_import_gives_identical_stats_and_balances(
    api_client: httpx.AsyncClient,
) -> None:
    source = await Api.register(api_client, "import-source")
    assert (await do_import(source, LEGACY)).status_code == 200
    extra = await source.create_deal(uahAmount="123.45", platform="Bybit")
    await source.send("POST", f"/api/v1/deals/{extra['id']}/void", headers={"If-Match": '"1"'})
    await source.send(
        "PUT", "/api/v1/warmup/cells", [{"date": "2025-01-05", "bank": "Monobank", "amount": "9"}]
    )
    exported = (await source.get("/api/v1/export")).json()
    assert exported["format"] == "zazor-export-v2"

    target = await Api.register(api_client, "import-target")
    result = await do_import(target, exported)
    assert result.status_code == 200, result.text
    assert result.json()["skipped"] == []
    assert await snapshot(target) == await snapshot(source)
    voided = (await target.get("/api/v1/deals", includeVoided="true")).json()["items"]
    assert any(d["status"] == "void" for d in voided)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "payload",
    [
        b"not json",
        b"[1, 2, 3]",
        b'{"cards": "nope"}',
        b'{"unexpected": 1}',
        b'{"deals": [{"id": "x", "ts": "yesterday", "direction": "sell"}]}',
        b'{"settings": {"usdtRate": NaN}}',
        b'{"cards": [{"id": "c", "bank": "x", "isFop": "maybe"}]}',
        b'{"format": "zazor-export-v2", "cards": []}',
    ],
)
async def test_malformed_or_hostile_json_is_rejected(
    api_client: httpx.AsyncClient, payload: bytes
) -> None:
    api = await Api.register(api_client, "import-hostile")
    response = await do_import(api, payload)
    assert response.status_code == 422, response.text
    assert response.headers["content-type"].startswith("application/problem+json")
    assert (await api.get("/api/v1/cards")).json() == []


@pytest.mark.asyncio
async def test_oversized_import_is_413(api_client: httpx.AsyncClient) -> None:
    api = await Api.register(api_client, "import-big")
    huge = b'{"warmNotes": {"2025-01-01": "' + b"x" * (5 * 1024 * 1024) + b'"}}'
    response = await do_import(api, huge)
    assert response.status_code == 413


@pytest.mark.asyncio
async def test_demo_seed_is_idempotent(
    api_client: httpx.AsyncClient,
    api_app: FastAPI,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    api = await Api.register(api_client, "import-demo")
    demo = tmp_path / "demo.json"
    demo.write_text(json.dumps(LEGACY), encoding="utf-8")
    monkeypatch.setattr(import_service, "DEMO_PATH", demo)
    owner = UUID(api.user_id)
    async with api_app.state.session_factory() as session:
        assert await import_service.seed_demo_data(session, owner, "Europe/Kyiv") is True
        await session.commit()
        assert await import_service.seed_demo_data(session, owner, "Europe/Kyiv") is False
        await session.commit()
        count = await session.scalar(select(func.count(Card.id)).where(Card.owner_id == owner))
    assert count == 3
    # Demo dates are shifted so the latest deal is "today".
    stats = (await api.get("/api/v1/stats", period="today")).json()["current"]
    assert stats["count"] == 2
