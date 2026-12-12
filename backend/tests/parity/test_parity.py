"""T2.10 — backend results must match the old calc.ts oracle (golden.json) at 6 dp.

Regenerate the fixtures with ``frontend/scripts/export-golden.ts`` (see README.md here).
"""

import json
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select

from app.deps import CurrentUser
from app.modules.balances import repo as balances_repo
from app.modules.cards.limits import aggregate_group_usage
from app.modules.cards.models import Card, LimitGroup
from app.modules.plans import repo as plans_repo
from app.modules.stats.service import compute_period
from tests.helpers import Api

GOLDEN = json.loads((Path(__file__).parent / "golden.json").read_text(encoding="utf-8"))
DATASETS = {dataset["name"]: dataset for dataset in GOLDEN["datasets"]}
TOLERANCE = Decimal("0.000001")
SIDE_FIELDS = {
    "sellCount": ("sell", "count"),
    "buyCount": ("buy", "count"),
    "sellQty": ("sell", "qty_usdt"),
    "buyQty": ("buy", "qty_usdt"),
    "sellUah": ("sell", "uah"),
    "buyUah": ("buy", "uah"),
}
STAT_FIELDS = {
    "count": None,
    "sellCount": "sell_count",
    "buyCount": "buy_count",
    "sellQty": "sell_qty",
    "buyQty": "buy_qty",
    "sellUah": "sell_uah",
    "buyUah": "buy_uah",
    "avgSell": "avg_sell",
    "avgBuy": "avg_buy",
    "spread": "spread",
    "spreadPct": "spread_pct",
    "matched": "matched_usdt",
    "gross": "gross_usdt",
    "exchFees": "exchange_fees_usdt",
    "bankFeesUsdt": "bank_fees_usdt",
    "warmUsdt": "warm_usdt",
    "warmUah": "warm_uah",
    "net": "net_usdt",
    "netUah": "net_uah",
    "turnoverUah": "turnover_uah",
    "turnoverUsdt": "turnover_usdt",
    "totalFeesUah": "total_fees_uah",
}


def close(actual: Decimal | int | None, expected: float | int | None, label: str) -> None:
    if expected is None or actual is None:
        assert actual is None and expected is None, f"{label}: {actual} != {expected}"
        return
    diff = abs(Decimal(actual) - Decimal(str(expected)))
    # Old values are binary floats: allow 6 dp absolute, or relative for very large sums.
    allowed = max(TOLERANCE, abs(Decimal(str(expected))) * Decimal("1e-12"))
    assert diff <= allowed, f"{label}: backend {actual} vs calc.ts {expected}"


def tagged_input(dataset: dict[str, Any]) -> dict[str, Any]:
    """Carry legacy ids through the import in fields the oracle ignores (notes / memo)."""
    data = json.loads(json.dumps(dataset["input"]))
    for card in data["cards"]:
        card["notes"] = card["id"]
    for deal in data["deals"]:
        deal["memo"] = deal["id"]
    return data


@pytest.mark.asyncio
@pytest.mark.parametrize("name", sorted(DATASETS))
async def test_backend_matches_calc_ts(
    name: str, api_client: httpx.AsyncClient, api_app: FastAPI
) -> None:
    dataset = DATASETS[name]
    expected = dataset["expected"]
    api = await Api.register(api_client, f"parity-{name}")
    response = await api.client.post(
        "/api/v1/import/legacy",
        content=json.dumps(tagged_input(dataset)).encode(),
        headers={**api.headers, "Content-Type": "application/json"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["skipped"] == []
    owner = UUID(api.user_id)
    user = CurrentUser(owner, "parity@example.test", None, dataset["timezone"], (), ())
    settings = dataset["input"]["settings"]
    rate = Decimal(str(settings["usdtRate"]))

    async with api_app.state.session_factory() as session:
        cards = list((await session.scalars(select(Card).where(Card.owner_id == owner))).all())
        old_to_new = {str(row.notes): row.id for row in cards}
        new_to_old = {v: k for k, v in old_to_new.items()}

        for window in expected["stats"]:
            stats = await compute_period(
                session,
                user,
                (date.fromisoformat(window["from"]), date.fromisoformat(window["to"])),
                rate,
            )
            for js_key, attr in STAT_FIELDS.items():
                if js_key == "count":
                    actual: Any = stats.sell.count + stats.buy.count
                elif js_key in SIDE_FIELDS:
                    side_name, field = SIDE_FIELDS[js_key]
                    actual = getattr(getattr(stats, side_name), field)
                else:
                    actual = getattr(stats, attr or "")
                close(
                    actual,
                    window[js_key],
                    f"{name} stats {window['from']}..{window['to']} {js_key}",
                )

        balances = await balances_repo.card_balances(session, owner)
        for old_id, value in expected["cardBalances"].items():
            close(balances[old_to_new[old_id]], value, f"{name} card balance {old_id}")

        exchanges = await balances_repo.exchange_balances(session, owner)
        for platform, value in expected["exchangeBalances"].items():
            close(exchanges.get(platform, Decimal(0)), value, f"{name} exchange {platform}")

        group_rows = list(
            (await session.scalars(select(LimitGroup).where(LimitGroup.owner_id == owner))).all()
        )
        usage = await aggregate_group_usage(
            session,
            owner,
            group_rows,
            datetime.fromisoformat(dataset["at"].replace("Z", "+00:00")),
            timezone_name=dataset["timezone"],
            mode=settings["turnoverMode"],
        )
        group_of = {row.id: row.limit_group_id for row in cards}
        for old_id, limits in expected["limits"].items():
            group_usage = usage[group_of[old_to_new[old_id]]]
            for window in ("day", "month"):
                actual_window = getattr(group_usage, window)
                close(
                    actual_window.turnover,
                    limits[window]["turnover"],
                    f"{name} {old_id} {window} turnover",
                )
                close(actual_window.ops, limits[window]["ops"], f"{name} {old_id} {window} ops")

        fact = await plans_repo.fact_by_card_day(
            session,
            owner,
            datetime(2000, 1, 1, tzinfo=UTC),
            datetime(2100, 1, 1, tzinfo=UTC),
            timezone_name=dataset["timezone"],
            mode=settings["turnoverMode"],
        )
        actual_fact = {
            f"{day.isoformat()}|{new_to_old[card_id]}": amount for day, card_id, amount in fact
        }
        assert set(actual_fact) == set(expected["fact"]), f"{name} fact keys"
        for key, value in expected["fact"].items():
            close(actual_fact[key], value, f"{name} fact {key}")

    balances_body = (await api.get("/api/v1/balances")).json()
    for key in ("onCards", "frozen", "onExchanges", "total"):
        diff = abs(Decimal(balances_body[key]) - Decimal(str(expected["capital"][key])))
        assert diff <= Decimal("0.005"), f"{name} capital {key}"

    deals: list[dict[str, Any]] = []
    cursor = None
    while True:
        params: dict[str, Any] = {"limit": 200, **({"cursor": cursor} if cursor else {})}
        page = (await api.get("/api/v1/deals", **params)).json()
        deals.extend(page["items"])
        cursor = page["nextCursor"]
        if not cursor:
            break
    real = {deal["memo"]: Decimal(deal["realPrice"]) for deal in deals}
    assert set(real) == set(expected["realPrice"])
    for old_id, value in expected["realPrice"].items():
        close(real[old_id], value, f"{name} realPrice {old_id}")
