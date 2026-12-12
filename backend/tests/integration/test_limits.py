"""T2.5 — limit group usage, tones and deal warnings."""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import event

from tests.helpers import Api, deal_payload


def usage_of(preview: dict[str, Any], group_id: str) -> dict[str, Any]:
    for row in preview["usageAfter"]:
        if row["limitGroupId"] == group_id:
            result: dict[str, Any] = row
            return result
    raise AssertionError(f"group {group_id} not in usageAfter")


async def preview(api: Api, **kwargs: Any) -> dict[str, Any]:
    exclude = kwargs.pop("exclude", None)
    params = {"excludeDealId": exclude} if exclude else {}
    allocations = kwargs.pop("allocations", None)
    response = await api.send(
        "POST", "/api/v1/deals/preview", deal_payload(allocations, **kwargs), **params
    )
    assert response.status_code == 200, response.text
    result: dict[str, Any] = response.json()
    return result


@contextmanager
def count_queries(app: FastAPI) -> Iterator[list[str]]:
    statements: list[str] = []
    sync_engine = app.state.db_engine.sync_engine

    def before(*args: Any) -> None:
        statements.append(str(args[2]))

    event.listen(sync_engine, "before_cursor_execute", before)
    try:
        yield statements
    finally:
        event.remove(sync_engine, "before_cursor_execute", before)


@pytest.mark.asyncio
async def test_bank_group_is_shared_across_cards_and_fop_is_separate(
    api_client: httpx.AsyncClient,
) -> None:
    api = await Api.register(api_client, "limits-shared")
    await api.set_settings(turnoverMode="in")
    first = await api.create_card(bank="Monobank")
    second = await api.create_card(bank="monobank")
    fop = await api.create_card(bank="Monobank", isFop=True)
    group = first["limitGroup"]["id"]
    assert second["limitGroup"]["id"] == group
    assert fop["limitGroup"]["id"] != group

    await api.create_deal(allocations=[(first["id"], "300.00")])
    await api.create_deal(allocations=[(second["id"], "200.00")])
    await api.create_deal(allocations=[(fop["id"], "50.00")])

    cards = {card["id"]: card for card in (await api.get("/api/v1/cards")).json()}
    for card_id in (first["id"], second["id"]):
        assert cards[card_id]["usage"]["day"] == {"turnover": "500.00", "ops": 2}
        assert cards[card_id]["usage"]["month"] == {"turnover": "500.00", "ops": 2}
    assert cards[fop["id"]]["usage"]["day"] == {"turnover": "50.00", "ops": 1}


@pytest.mark.asyncio
async def test_archived_cards_still_count_towards_their_group(
    api_client: httpx.AsyncClient,
) -> None:
    api = await Api.register(api_client, "limits-archived")
    await api.set_settings(turnoverMode="in")
    old = await api.create_card(bank="ПриватБанк")
    current = await api.create_card(bank="ПриватБанк")
    await api.create_deal(allocations=[(old["id"], "400.00")])
    archived = await api.send(
        "PATCH",
        f"/api/v1/cards/{old['id']}",
        {"status": "archived"},
        headers={"If-Match": f'"{old["version"]}"'},
    )
    assert archived.status_code == 200

    result = await preview(api, allocations=[(current["id"], "100.00")])
    assert usage_of(result, current["limitGroup"]["id"])["day"] == {
        "turnover": "500.00",
        "ops": 2,
    }


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("mode", "bank_turnover"),
    [("in", "300.00"), ("out", "200.00"), ("both", "500.00")],
)
async def test_turnover_mode_selects_directions_but_fop_is_forced_in(
    api_client: httpx.AsyncClient,
    mode: str,
    bank_turnover: str,
) -> None:
    api = await Api.register(api_client, f"limits-mode-{mode}")
    await api.set_settings(turnoverMode=mode)
    bank = await api.create_card(bank="Sense Bank")
    fop = await api.create_card(bank="Sense Bank", isFop=True)
    await api.create_deal(direction="sell", allocations=[(bank["id"], "300.00")])
    await api.create_deal(direction="buy", allocations=[(bank["id"], "200.00")])
    await api.create_deal(direction="sell", allocations=[(fop["id"], "70.00")])
    await api.create_deal(direction="buy", allocations=[(fop["id"], "30.00")])

    cards = {card["id"]: card for card in (await api.get("/api/v1/cards")).json()}
    assert cards[bank["id"]]["usage"]["day"] == {"turnover": bank_turnover, "ops": 2}
    assert cards[fop["id"]]["usage"]["day"] == {"turnover": "70.00", "ops": 2}


@pytest.mark.asyncio
async def test_voided_and_transit_deals_are_excluded(api_client: httpx.AsyncClient) -> None:
    api = await Api.register(api_client, "limits-void")
    await api.set_settings(turnoverMode="both")
    card = await api.create_card()
    voided = await api.create_deal(allocations=[(card["id"], "100.00")])
    await api.create_deal()  # transit, no allocations
    response = await api.send(
        "POST",
        f"/api/v1/deals/{voided['id']}/void",
        headers={"If-Match": f'"{voided["version"]}"'},
    )
    assert response.status_code == 200

    listed = (await api.get(f"/api/v1/cards/{card['id']}")).json()
    assert listed["usage"]["day"] == {"turnover": "0.00", "ops": 0}


@pytest.mark.asyncio
async def test_month_boundary_and_dst_day_windows_use_user_timezone(
    api_client: httpx.AsyncClient,
) -> None:
    api = await Api.register(api_client, "limits-tz")
    await api.set_settings(turnoverMode="both")
    card = await api.create_card()
    group = card["limitGroup"]["id"]
    # 2025-03-31 23:30 Kyiv (UTC+3 after DST switch on 30 March) == 20:30 UTC.
    await api.create_deal(ts="2025-03-31T20:30:00Z", allocations=[(card["id"], "100.00")])
    # 2025-04-01 00:30 Kyiv == 2025-03-31 21:30 UTC: next local day AND next month.
    await api.create_deal(ts="2025-03-31T21:30:00Z", allocations=[(card["id"], "40.00")])
    # DST day (23 h long): 2025-03-30 00:00..24:00 Kyiv == 29 Mar 22:00 UTC..30 Mar 21:00 UTC.
    await api.create_deal(ts="2025-03-29T22:30:00Z", allocations=[(card["id"], "7.00")])
    await api.create_deal(ts="2025-03-30T20:59:00Z", allocations=[(card["id"], "3.00")])

    april = await preview(api, ts="2025-04-01T08:00:00Z", allocations=[(card["id"], "1.00")])
    assert usage_of(april, group)["day"] == {"turnover": "41.00", "ops": 2}
    assert usage_of(april, group)["month"] == {"turnover": "41.00", "ops": 2}

    march = await preview(api, ts="2025-03-31T10:00:00Z", allocations=[(card["id"], "1.00")])
    assert usage_of(march, group)["day"] == {"turnover": "101.00", "ops": 2}
    assert usage_of(march, group)["month"] == {"turnover": "111.00", "ops": 4}

    dst_day = await preview(api, ts="2025-03-30T12:00:00Z", allocations=[(card["id"], "1.00")])
    assert usage_of(dst_day, group)["day"] == {"turnover": "11.00", "ops": 3}


@pytest.mark.asyncio
async def test_warnings_on_preview_create_and_update_exclude_the_edited_deal(
    api_client: httpx.AsyncClient,
) -> None:
    api = await Api.register(api_client, "limits-warn")
    await api.set_settings(turnoverMode="in")
    card = await api.create_card(dailyLimit="1000.00", monthlyLimit="0.00", dailyOps=0)
    group = card["limitGroup"]["id"]
    ts = datetime(2025, 5, 10, 9, 0, tzinfo=UTC).isoformat()

    created = await api.create_deal(ts=ts, allocations=[(card["id"], "750.00")])
    listed = (await api.get(f"/api/v1/cards/{card['id']}")).json()
    assert listed["usage"]["tones"]["monthTurnover"] == "none"  # monthly limit 0 = no limit
    assert [(w["code"], w["tone"], w["pct"]) for w in created["warnings"]] == [
        ("LIMIT_DAILY_TURNOVER", "warn", "75.00")
    ]
    assert created["warnings"][0]["limitGroupId"] == group
    assert created["warnings"][0]["used"] == "750.00"

    over = await preview(api, ts=ts, allocations=[(card["id"], "300.00")])
    assert [(w["code"], w["tone"]) for w in over["warnings"]] == [("LIMIT_DAILY_TURNOVER", "neg")]

    # Editing the existing deal must not count it twice.
    edited = await preview(api, ts=ts, allocations=[(card["id"], "800.00")], exclude=created["id"])
    assert usage_of(edited, group)["day"]["turnover"] == "800.00"
    patched = await api.send(
        "PATCH",
        f"/api/v1/deals/{created['id']}",
        {
            "uahAmount": "500.00",
            "allocations": [{"cardId": card["id"], "amount": "500.00", "fee": "0"}],
        },
        headers={"If-Match": '"1"'},
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["warnings"] == []
    assert usage_of(patched.json(), group)["day"]["turnover"] == "500.00"

    # Fetched deals never carry stale warnings.
    fetched = (await api.get(f"/api/v1/deals/{created['id']}")).json()
    assert fetched["warnings"] == []


@pytest.mark.asyncio
async def test_preview_excluding_a_foreign_deal_is_404(api_client: httpx.AsyncClient) -> None:
    owner = await Api.register(api_client, "limits-owner")
    other = await Api.register(api_client, "limits-other")
    deal = await owner.create_deal()
    response = await other.send(
        "POST", "/api/v1/deals/preview", deal_payload(), excludeDealId=deal["id"]
    )
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_card_list_usage_uses_constant_number_of_queries(
    api_client: httpx.AsyncClient,
    api_app: FastAPI,
) -> None:
    api = await Api.register(api_client, "limits-n1")
    first = await api.create_card(bank="Monobank")
    await api.create_deal(allocations=[(first["id"], "10.00")])
    with count_queries(api_app) as few:
        assert (await api.get("/api/v1/cards")).status_code == 200

    for bank in ("ПриватБанк", "Sense Bank", "Raiffeisen", "ПУМБ"):
        card = await api.create_card(bank=bank)
        await api.create_deal(allocations=[(card["id"], "10.00")])
    await api.create_card(bank="Monobank", isFop=True)
    with count_queries(api_app) as many:
        assert len((await api.get("/api/v1/cards")).json()) == 6

    assert len(many) == len(few)
