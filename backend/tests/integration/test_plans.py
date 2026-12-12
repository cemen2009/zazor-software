"""T2.8 — planner cells and server-computed fact."""

from typing import Any

import httpx
import pytest

from tests.helpers import Api


async def plans(api: Api, date_from: str, date_to: str) -> dict[str, Any]:
    response = await api.get("/api/v1/plans", **{"from": date_from, "to": date_to})
    assert response.status_code == 200, response.text
    result: dict[str, Any] = response.json()
    return result


def fact_map(body: dict[str, Any]) -> dict[tuple[str, str], str]:
    return {(row["date"], row["cardId"]): row["amount"] for row in body["fact"]}


@pytest.mark.asyncio
async def test_fact_respects_mode_fop_voids_and_user_timezone(
    api_client: httpx.AsyncClient,
) -> None:
    api = await Api.register(api_client, "plans-fact")
    await api.set_settings(turnoverMode="out")
    card = await api.create_card()
    fop = await api.create_card(isFop=True)
    # 2025-06-01 00:30 Kyiv (UTC+3) == 2025-05-31 21:30 UTC → counts on 1 June locally.
    await api.create_deal(
        ts="2025-05-31T21:30:00Z", direction="buy", allocations=[(card["id"], "100.00")]
    )
    await api.create_deal(
        ts="2025-06-01T10:00:00Z", direction="sell", allocations=[(card["id"], "999.00")]
    )
    await api.create_deal(
        ts="2025-06-01T10:00:00Z", direction="sell", allocations=[(fop["id"], "40.00")]
    )
    await api.create_deal(
        ts="2025-06-01T11:00:00Z", direction="buy", allocations=[(fop["id"], "60.00")]
    )
    voided = await api.create_deal(
        ts="2025-06-01T12:00:00Z", direction="buy", allocations=[(card["id"], "5.00")]
    )
    response = await api.send(
        "POST", f"/api/v1/deals/{voided['id']}/void", headers={"If-Match": '"1"'}
    )
    assert response.status_code == 200

    june = fact_map(await plans(api, "2025-06-01", "2025-07-01"))
    assert june == {
        ("2025-06-01", card["id"]): "100.00",
        ("2025-06-01", fop["id"]): "40.00",
    }
    usage = {
        row["limitGroupId"]: row
        for row in (await plans(api, "2025-06-01", "2025-07-01"))["groupUsage"]
    }
    assert usage[card["limitGroup"]["id"]] == {
        "limitGroupId": card["limitGroup"]["id"],
        "turnover": "100.00",
        "ops": 2,
    }
    assert usage[fop["limitGroup"]["id"]]["turnover"] == "40.00"
    may = await plans(api, "2025-05-01", "2025-06-01")
    assert may["fact"] == []

    await api.set_settings(turnoverMode="both")
    june = fact_map(await plans(api, "2025-06-01", "2025-07-01"))
    assert june[("2025-06-01", card["id"])] == "1099.00"
    assert june[("2025-06-01", fop["id"])] == "40.00"


@pytest.mark.asyncio
async def test_cells_upsert_delete_and_bulk_atomicity(api_client: httpx.AsyncClient) -> None:
    api = await Api.register(api_client, "plans-cells")
    other = await Api.register(api_client, "plans-cells-other")
    card = await api.create_card()
    foreign = await other.create_card()

    response = await api.send(
        "PUT",
        "/api/v1/plans/cells",
        [
            {"date": "2025-06-02", "cardId": card["id"], "cell": {"amount": "500"}},
            {
                "date": "2025-06-03",
                "cardId": card["id"],
                "cell": {"amount": "0", "comment": "вихідний", "done": True},
            },
        ],
    )
    assert response.status_code == 204, response.text
    body = await plans(api, "2025-06-01", "2025-07-01")
    assert [(c["date"], c["amount"], c["comment"], c["done"]) for c in body["cells"]] == [
        ("2025-06-02", "500.00", None, False),
        ("2025-06-03", "0.00", "вихідний", True),
    ]

    # One invalid item (foreign card) → nothing is written.
    failed = await api.send(
        "PUT",
        "/api/v1/plans/cells",
        [
            {"date": "2025-06-02", "cardId": card["id"], "cell": None},
            {"date": "2025-06-04", "cardId": foreign["id"], "cell": {"amount": "1"}},
        ],
    )
    assert failed.status_code == 404
    negative = await api.send(
        "PUT",
        "/api/v1/plans/cells",
        [
            {"date": "2025-06-02", "cardId": card["id"], "cell": None},
            {"date": "2025-06-04", "cardId": card["id"], "cell": {"amount": "-1"}},
        ],
    )
    assert negative.status_code == 422
    assert len((await plans(api, "2025-06-01", "2025-07-01"))["cells"]) == 2

    # null and "empty" cells delete; update overwrites.
    await api.send(
        "PUT",
        "/api/v1/plans/cells",
        [
            {"date": "2025-06-02", "cardId": card["id"], "cell": {"amount": "750", "done": True}},
            {"date": "2025-06-03", "cardId": card["id"], "cell": {"amount": "0", "comment": " "}},
        ],
    )
    body = await plans(api, "2025-06-01", "2025-07-01")
    assert [(c["date"], c["amount"], c["done"]) for c in body["cells"]] == [
        ("2025-06-02", "750.00", True)
    ]
    assert (await other.get("/api/v1/plans", **{"from": "2025-06-01", "to": "2025-07-01"})).json()[
        "cells"
    ] == []
    bad = await api.get("/api/v1/plans", **{"from": "2025-07-01", "to": "2025-06-01"})
    assert bad.status_code == 400
