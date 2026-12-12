"""T2.9 — /stats and /stats/series over real data, boundaries in Europe/Kyiv."""

from typing import Any

import httpx
import pytest

from tests.helpers import Api


async def stats(api: Api, **params: Any) -> dict[str, Any]:
    response = await api.get("/api/v1/stats", **params)
    assert response.status_code == 200, response.text
    result: dict[str, Any] = response.json()
    return result


@pytest.mark.asyncio
async def test_period_stats_match_hand_computed_values(api_client: httpx.AsyncClient) -> None:
    api = await Api.register(api_client, "stats-period")
    await api.set_settings(makerPct="1.0000")
    card = await api.create_card()
    await api.create_deal(
        ts="2025-07-01T09:00:00Z",
        exFeeMode="maker",
        allocations=[(card["id"], "1000.00", "10.00")],
    )
    await api.create_deal(
        ts="2025-07-01T10:00:00Z", direction="buy", uahAmount="780.00", price="39.000000"
    )
    await api.send(
        "POST", "/api/v1/expenses", {"date": "2025-07-01", "bank": "Monobank", "amount": "39.00"}
    )
    # 2025-07-02 00:30 Kyiv — outside [1 Jul, 2 Jul) even though it is 1 Jul in UTC.
    await api.create_deal(ts="2025-07-01T21:30:00Z", uahAmount="5000.00")
    # Voided deals never count.
    voided = await api.create_deal(ts="2025-07-01T11:00:00Z", uahAmount="777.00")
    await api.send("POST", f"/api/v1/deals/{voided['id']}/void", headers={"If-Match": '"1"'})

    body = await stats(api, **{"from": "2025-07-01", "to": "2025-07-02"})
    current = body["current"]
    assert body["previous"] is None
    assert (current["sellCount"], current["buyCount"], current["count"]) == (1, 1, 2)
    assert current["sellQty"] == "25.000000" and current["buyQty"] == "20.000000"
    assert current["unclosed"] == "5.000000"
    assert current["gross"] == "0.512821"
    assert current["exchFees"] == "0.200000"
    assert current["bankFeesUsdt"] == "0.205128"
    assert current["warmUah"] == "39.00" and current["warmUsdt"] == "1.000000"
    assert current["net"] == "-0.892308" and current["netUah"] == "-34.80"
    assert current["turnoverUah"] == "1780.00"

    next_day = (await stats(api, **{"from": "2025-07-02", "to": "2025-07-03"}))["current"]
    assert next_day["sellUah"] == "5000.00" and next_day["net"] is None


@pytest.mark.asyncio
async def test_compare_returns_previous_window_and_series_is_per_day(
    api_client: httpx.AsyncClient,
) -> None:
    api = await Api.register(api_client, "stats-compare")
    await api.create_deal(ts="2025-07-03T08:00:00Z", uahAmount="400.00")
    await api.create_deal(
        ts="2025-07-03T09:00:00Z", direction="buy", uahAmount="390.00", price="39"
    )
    await api.create_deal(ts="2025-07-05T08:00:00Z", uahAmount="100.00")

    body = await stats(api, **{"from": "2025-07-05", "to": "2025-07-07", "compare": "true"})
    assert body["previous"]["dateFrom"] == "2025-07-03"
    assert body["previous"]["dateTo"] == "2025-07-05"
    assert body["previous"]["net"] == "0.256410"
    assert body["current"]["sellUah"] == "100.00"

    default = await stats(api, period="all", compare="true")
    assert default["previous"] is None and default["current"]["count"] == 3
    month = await stats(api, period="month", compare="true")
    assert month["previous"] is not None
    assert month["previous"]["dateFrom"].endswith("-01")

    series = await api.get("/api/v1/stats/series", **{"from": "2025-07-02", "to": "2025-07-06"})
    assert series.status_code == 200
    items = series.json()["items"]
    assert [item["dateFrom"] for item in items] == [
        "2025-07-02",
        "2025-07-03",
        "2025-07-04",
        "2025-07-05",
    ]
    assert [item["count"] for item in items] == [0, 2, 0, 1]
    assert items[1]["net"] == "0.256410"


@pytest.mark.asyncio
async def test_invalid_period_parameters(api_client: httpx.AsyncClient) -> None:
    api = await Api.register(api_client, "stats-invalid")
    assert (
        await api.get("/api/v1/stats", period="month", **{"from": "2025-01-01"})
    ).status_code == 400
    assert (
        await api.get("/api/v1/stats", **{"from": "2025-01-02", "to": "2025-01-01"})
    ).status_code == 400
    assert (await api.get("/api/v1/stats", period="week")).status_code == 422
