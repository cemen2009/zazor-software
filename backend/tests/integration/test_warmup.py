"""T2.7 — warmup cells, notes and expenses CRUD."""

from uuid import UUID

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select

from app.modules.warmup.models import Expense
from tests.helpers import Api

DAY = "2025-02-03"


async def put_cells(api: Api, cells: list[dict[str, object]]) -> httpx.Response:
    return await api.send("PUT", "/api/v1/warmup/cells", cells)


async def cell_rows(api_app: FastAPI, owner: str) -> list[Expense]:
    async with api_app.state.session_factory() as session:
        statement = select(Expense).where(Expense.owner_id == UUID(owner)).order_by(Expense.date)
        return list((await session.scalars(statement)).all())


@pytest.mark.asyncio
async def test_cell_replaces_all_expenses_of_bank_day_and_keeps_posted_at(
    api_client: httpx.AsyncClient,
    api_app: FastAPI,
) -> None:
    api = await Api.register(api_client, "warm-cell")
    paused = await api.create_card(bank="Монобанк", status="paused")
    active = await api.create_card(bank="monobank")
    await api.create_card(bank="Монобанк", isFop=True)
    for amount in ("10.00", "20.00"):
        created = await api.send(
            "POST",
            "/api/v1/expenses",
            {"date": DAY, "bank": "monobank", "amount": amount, "note": f"n{amount}"},
        )
        assert created.status_code == 201, created.text
    rows = await cell_rows(api_app, api.user_id)
    assert {row.bank for row in rows} == {"Монобанк"}
    first_posted = rows[0].posted_at

    response = await put_cells(
        api, [{"date": DAY, "bank": "Monobank", "amount": "55.50", "category": "utility"}]
    )
    assert response.status_code == 200, response.text
    rows = await cell_rows(api_app, api.user_id)
    assert len(rows) == 1
    assert rows[0].amount == 55.5
    assert rows[0].category == "utility"
    assert rows[0].note == "n10.00; n20.00"
    assert rows[0].posted_at == first_posted

    # New cell on an empty day defaults to the active, non-FOP card of the bank.
    await put_cells(api, [{"date": "2025-02-04", "bank": "Монобанк", "amount": "1.00"}])
    new_row = next(row for row in await cell_rows(api_app, api.user_id) if row.date.day == 4)
    assert new_row.card_id == UUID(active["id"])
    assert new_row.card_id != UUID(paused["id"])
    assert new_row.category == "other"

    # Idempotent re-PUT.
    again = await put_cells(
        api, [{"date": DAY, "bank": "Monobank", "amount": "55.50", "category": "utility"}]
    )
    assert again.status_code == 200
    assert len(await cell_rows(api_app, api.user_id)) == 2

    # null clears.
    await put_cells(api, [{"date": DAY, "bank": "Monobank", "amount": None}])
    assert [row.date.day for row in await cell_rows(api_app, api.user_id)] == [4]


@pytest.mark.asyncio
async def test_bulk_put_is_atomic(api_client: httpx.AsyncClient, api_app: FastAPI) -> None:
    api = await Api.register(api_client, "warm-atomic")
    other = await Api.register(api_client, "warm-atomic-other")
    foreign = await other.create_card()
    valid = {"date": DAY, "bank": "Monobank", "amount": "5.00"}

    negative = await put_cells(api, [valid, {"date": DAY, "bank": "ПУМБ", "amount": "-1"}])
    assert negative.status_code == 422
    foreign_card = await put_cells(
        api, [valid, {"date": DAY, "bank": "ПУМБ", "amount": "1", "cardId": foreign["id"]}]
    )
    assert foreign_card.status_code == 404
    duplicate = await put_cells(api, [valid, {**valid, "bank": "monobank"}])
    assert duplicate.status_code == 400
    assert await cell_rows(api_app, api.user_id) == []


@pytest.mark.asyncio
async def test_notes_and_range_reads(api_client: httpx.AsyncClient) -> None:
    api = await Api.register(api_client, "warm-notes")
    assert (await api.send("PUT", f"/api/v1/warmup/notes/{DAY}", {"note": "АТБ"})).json() == {
        "date": DAY,
        "note": "АТБ",
    }
    await api.send("PUT", "/api/v1/warmup/notes/2025-03-01", {"note": "next month"})
    await put_cells(api, [{"date": DAY, "bank": "Monobank", "amount": "5.00"}])

    feb = (await api.get("/api/v1/warmup", **{"from": "2025-02-01", "to": "2025-03-01"})).json()
    assert [note["note"] for note in feb["notes"]] == ["АТБ"]
    assert [row["amount"] for row in feb["expenses"]] == ["5.00"]

    await api.send("PUT", f"/api/v1/warmup/notes/{DAY}", {"note": "  "})
    feb = (await api.get("/api/v1/warmup", **{"from": "2025-02-01", "to": "2025-03-01"})).json()
    assert feb["notes"] == []
    bad = await api.get("/api/v1/warmup", **{"from": "2025-03-01", "to": "2025-02-01"})
    assert bad.status_code == 400


@pytest.mark.asyncio
async def test_expense_crud_is_owner_scoped_and_reduces_card_balance(
    api_client: httpx.AsyncClient,
) -> None:
    api = await Api.register(api_client, "warm-crud")
    other = await Api.register(api_client, "warm-crud-other")
    card = await api.create_card(initialBalance="100.00")

    created = await api.send(
        "POST",
        "/api/v1/expenses",
        {"date": DAY, "cardId": card["id"], "amount": "30.00", "category": "topup"},
    )
    assert created.status_code == 201
    assert created.json()["bank"] == "Монобанк"
    assert (await api.get(f"/api/v1/cards/{card['id']}")).json()["balance"] == "70.00"

    assert (await other.get("/api/v1/expenses")).json() == []
    foreign_delete = await other.send("DELETE", f"/api/v1/expenses/{created.json()['id']}")
    assert foreign_delete.status_code == 404
    no_bank = await api.send("POST", "/api/v1/expenses", {"date": DAY, "amount": "1.00"})
    assert no_bank.status_code == 400

    deleted = await api.send("DELETE", f"/api/v1/expenses/{created.json()['id']}")
    assert deleted.status_code == 204
    assert (await api.get(f"/api/v1/cards/{card['id']}")).json()["balance"] == "100.00"
