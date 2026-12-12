from datetime import date
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.deps import CurrentUser
from app.domain.banks import canonical_bank
from app.domain.money import quantize_uah
from app.errors import BadRequestError, NotFoundError
from app.modules.cards.models import Card
from app.modules.plans.models import WarmNote
from app.modules.warmup import repo
from app.modules.warmup.models import Expense
from app.modules.warmup.schemas import (
    ExpenseCreate,
    ExpenseResponse,
    WarmCellInput,
    WarmNoteInput,
    WarmNoteResponse,
    WarmupResponse,
)


def _check_period(date_from: date | None, date_to: date | None) -> None:
    if date_from is not None and date_to is not None and date_from >= date_to:
        raise BadRequestError("invalid_period", "from must be earlier than to")


async def list_expenses(
    session: AsyncSession,
    user: CurrentUser,
    date_from: date | None,
    date_to: date | None,
) -> list[ExpenseResponse]:
    _check_period(date_from, date_to)
    rows = await repo.list_expenses(session, user.id, date_from, date_to)
    return [ExpenseResponse.model_validate(row) for row in rows]


async def get_warmup(
    session: AsyncSession,
    user: CurrentUser,
    date_from: date | None,
    date_to: date | None,
) -> WarmupResponse:
    _check_period(date_from, date_to)
    expenses = await repo.list_expenses(session, user.id, date_from, date_to)
    notes = await repo.list_notes(session, user.id, date_from, date_to)
    return WarmupResponse(
        expenses=[ExpenseResponse.model_validate(row) for row in expenses],
        notes=[WarmNoteResponse(date=row.date, note=row.note) for row in notes],
    )


def _card(cards: dict[UUID, Card], card_id: UUID) -> Card:
    card = cards.get(card_id)
    if card is None:
        raise NotFoundError("card_not_found", "Card not found")
    return card


def _default_card(cards: list[Card], bank: str) -> UUID | None:
    candidates = [card for card in cards if not card.is_fop and card.bank == bank]
    active = next((card for card in candidates if card.status == "active"), None)
    chosen = active or (candidates[0] if candidates else None)
    return chosen.id if chosen else None


async def create_expense(
    session: AsyncSession,
    user: CurrentUser,
    body: ExpenseCreate,
) -> ExpenseResponse:
    cards = {card.id: card for card in await repo.owner_cards(session, user.id)}
    card = _card(cards, body.card_id) if body.card_id is not None else None
    bank_source = body.bank or (card.bank if card is not None else None)
    if not bank_source:
        raise BadRequestError("bank_required", "Either bank or cardId is required")
    expense = Expense(
        owner_id=user.id,
        date=body.date,
        bank=canonical_bank(bank_source),
        card_id=body.card_id,
        category=body.category,
        amount=quantize_uah(body.amount),
        note=body.note,
    )
    session.add(expense)
    await session.commit()
    await session.refresh(expense)
    return ExpenseResponse.model_validate(expense)


async def delete_expense(session: AsyncSession, user: CurrentUser, expense_id: UUID) -> None:
    expense = await repo.get_expense(session, user.id, expense_id)
    if expense is None:
        raise NotFoundError("expense_not_found", "Expense not found")
    await session.delete(expense)
    await session.commit()


async def put_cells(
    session: AsyncSession,
    user: CurrentUser,
    cells: list[WarmCellInput],
) -> WarmupResponse:
    """Replace-per-(date, bank) semantics; all cells are validated before anything is written."""
    cards_list = await repo.owner_cards(session, user.id)
    cards = {card.id: card for card in cards_list}
    seen: set[tuple[date, str]] = set()
    normalized: list[tuple[WarmCellInput, str]] = []
    for cell in cells:
        bank = canonical_bank(cell.bank)
        if (cell.date, bank) in seen:
            raise BadRequestError("duplicate_cell", "Each (date, bank) cell may appear only once")
        seen.add((cell.date, bank))
        if cell.card_id is not None:
            _card(cards, cell.card_id)
        normalized.append((cell, bank))

    for cell, bank in normalized:
        existing = await repo.cell_expenses(session, user.id, cell.date, bank)
        if cell.amount is None:
            await repo.delete_expenses(session, user.id, [row.id for row in existing])
            continue
        keep = existing[0] if existing else None
        previous_note = "; ".join(row.note for row in existing if row.note)
        if keep is None:
            keep = Expense(
                owner_id=user.id,
                date=cell.date,
                bank=bank,
                card_id=cell.card_id or _default_card(cards_list, bank),
                category=cell.category or "other",
                amount=quantize_uah(cell.amount),
                note=cell.note,
            )
            session.add(keep)
        else:
            # posted_at of the surviving row is preserved (immutable after create).
            keep.amount = quantize_uah(cell.amount)
            keep.category = cell.category or keep.category
            keep.note = cell.note if cell.note is not None else (previous_note or None)
            if cell.card_id is not None:
                keep.card_id = cell.card_id
            await repo.delete_expenses(session, user.id, [row.id for row in existing[1:]])
    await session.flush()
    await session.commit()
    if not cells:
        return WarmupResponse(expenses=[], notes=[])
    dates = sorted({cell.date for cell in cells})
    touched = {(cell.date, bank) for cell, bank in normalized}
    expenses = [
        row
        for row in await repo.list_expenses(session, user.id, dates[0], None)
        if (row.date, row.bank) in touched
    ]
    return WarmupResponse(
        expenses=[ExpenseResponse.model_validate(row) for row in expenses],
        notes=[],
    )


async def put_note(
    session: AsyncSession,
    user: CurrentUser,
    day: date,
    body: WarmNoteInput,
) -> WarmNoteResponse:
    note = await repo.get_note(session, user.id, day)
    text = body.note
    if not text.strip():
        if note is not None:
            await session.delete(note)
    elif note is None:
        session.add(WarmNote(owner_id=user.id, date=day, note=text))
    else:
        note.note = text
    await session.commit()
    return WarmNoteResponse(date=day, note=text if text.strip() else "")
