"""GET /deals summary block and period/settlement filters (DESIGN §16.1)."""

from datetime import UTC, datetime, timedelta

import httpx
import pytest

from tests.helpers import Api


@pytest.mark.asyncio
async def test_summary_covers_whole_filtered_set_and_filters(api_client: httpx.AsyncClient) -> None:
    api = await Api.register(api_client, "deal-list")
    card = await api.create_card()
    await api.create_deal(allocations=[(card["id"], "400.00", "2.00")])
    await api.create_deal(direction="buy", uahAmount="390.00", price="39")
    old = (datetime.now(UTC) - timedelta(days=40)).isoformat()
    await api.create_deal(ts=old, uahAmount="80.00")

    page = (await api.get("/api/v1/deals", limit=1)).json()
    assert len(page["items"]) == 1 and page["nextCursor"]
    assert page["summary"] == {
        "count": 3,
        "sellCount": 2,
        "buyCount": 1,
        "uah": "870.00",
        "usdt": "22.000000",
        "bankFees": "2.00",
    }
    today = (await api.get("/api/v1/deals", period="today")).json()["summary"]
    assert today["count"] == 2
    transit = (await api.get("/api/v1/deals", settlement="transit")).json()
    assert transit["summary"]["count"] == 2
    assert all(d["settlement"] == "transit" for d in transit["items"])
    both = await api.get("/api/v1/deals", period="today", **{"from": old})
    assert both.status_code == 400
