import base64
import binascii
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.deps import CurrentUser
from app.domain.fees import DealFees, calculate_deal_fees, quantity_usdt
from app.domain.money import quantize, quantize_price, quantize_uah, quantize_usdt
from app.errors import (
    BadRequestError,
    NotFoundError,
    PreconditionFailedError,
    PreconditionRequiredError,
    UnprocessableEntityError,
)
from app.modules.audit.service import record
from app.modules.deals import repo
from app.modules.deals.models import Deal, DealAllocation
from app.modules.deals.schemas import (
    AllocationInput,
    DealAllocationResponse,
    DealCreate,
    DealDerived,
    DealListResponse,
    DealPatch,
    DealPreviewResponse,
    DealResponse,
)
from app.modules.settings.models import UserSettings

CUSTOM_FEE_QUANTUM = Decimal("0.00000001")


@dataclass(frozen=True)
class PreparedDeal:
    uah_amount: Decimal
    price: Decimal
    ex_fee_custom: Decimal
    ex_fee_usdt: Decimal
    allocations: list[DealAllocation]
    fees: DealFees


def _require_version(if_match: str | None, version: int) -> None:
    if if_match is None:
        raise PreconditionRequiredError()
    try:
        expected = int(if_match.strip().removeprefix("W/").strip('"'))
    except ValueError as exc:
        raise PreconditionFailedError() from exc
    if expected != version:
        raise PreconditionFailedError()


async def _settings(session: AsyncSession, owner_id: UUID) -> UserSettings:
    settings = await repo.get_settings(session, owner_id)
    if settings is None:
        raise RuntimeError("User settings are missing")
    return settings


async def _prepare_deal(
    session: AsyncSession,
    user: CurrentUser,
    body: DealCreate,
    settings: UserSettings,
) -> PreparedDeal:
    uah_amount = quantize_uah(body.uah_amount)
    price = quantize_price(body.price)
    ex_fee_custom = quantize(body.ex_fee_custom, CUSTOM_FEE_QUANTUM)
    if body.settlement == "cards" and not body.allocations:
        raise UnprocessableEntityError(
            "allocations_required",
            "Card settlement requires an allocation",
        )
    if body.settlement == "transit" and body.allocations:
        raise UnprocessableEntityError(
            "transit_has_allocations",
            "Transit deals cannot have allocations",
        )

    card_ids = {allocation.card_id for allocation in body.allocations}
    cards = await repo.get_cards(session, user.id, card_ids)
    if len(cards) != len(card_ids):
        raise NotFoundError("card_not_found", "Card not found")
    if any(cards[allocation.card_id].status == "archived" for allocation in body.allocations):
        raise UnprocessableEntityError("archived_card", "Archived cards cannot be used in a deal")

    allocations = [
        DealAllocation(
            owner_id=user.id,
            card_id=allocation.card_id,
            amount=quantize_uah(allocation.amount),
            fee=quantize_uah(allocation.fee),
        )
        for allocation in body.allocations
    ]
    if body.settlement == "cards":
        allocated = quantize_uah(sum((row.amount for row in allocations), Decimal("0")))
        if allocated != uah_amount:
            raise UnprocessableEntityError(
                "allocation_sum_mismatch",
                "Allocation amounts must equal the deal UAH amount",
            )

    raw_fees = calculate_deal_fees(
        uah_amount=uah_amount,
        price=price,
        direction=body.direction,
        ex_fee_mode=body.ex_fee_mode,
        maker_pct=settings.maker_pct,
        taker_usdt=settings.taker_usdt,
        ex_fee_custom=ex_fee_custom,
        ex_fee_custom_unit=body.ex_fee_custom_unit,
        settlement=body.settlement,
        allocation_fees=[row.fee for row in allocations],
    )
    ex_fee_usdt = quantize_usdt(raw_fees.ex_fee_usdt)
    fees = _derive_fees(
        uah_amount,
        price,
        body.direction,
        ex_fee_usdt,
        raw_fees.bank_fees_uah,
    )
    if body.direction == "buy" and fees.usdt_net <= 0:
        raise UnprocessableEntityError(
            "exchange_fee_exceeds_amount",
            "Exchange fee must be less than the USDT quantity",
        )
    return PreparedDeal(uah_amount, price, ex_fee_custom, ex_fee_usdt, allocations, fees)


def _derive_fees(
    uah_amount: Decimal,
    price: Decimal,
    direction: str,
    ex_fee_usdt: Decimal,
    bank_fees_uah: Decimal,
) -> DealFees:
    qty = quantity_usdt(uah_amount, price)
    if direction == "sell":
        usdt_net = qty + ex_fee_usdt
        uah_net = uah_amount - bank_fees_uah
    else:
        usdt_net = qty - ex_fee_usdt
        uah_net = uah_amount + bank_fees_uah
    real_price = uah_net / usdt_net if usdt_net > 0 else Decimal("0")
    return DealFees(qty, ex_fee_usdt, bank_fees_uah, usdt_net, uah_net, real_price)


def _deal_derived(fees: DealFees) -> DealDerived:
    return DealDerived(
        qty_usdt=fees.qty_usdt,
        ex_fee_usdt=fees.ex_fee_usdt,
        bank_fees=fees.bank_fees_uah,
        usdt_net=fees.usdt_net,
        uah_net=fees.uah_net,
        real_price=fees.real_price,
        warnings=[],
        usage_after=None,
    )


def _deal_response(deal: Deal, allocations: list[DealAllocation]) -> DealResponse:
    bank_fees = (
        sum((allocation.fee for allocation in allocations), Decimal("0"))
        if deal.settlement == "cards"
        else Decimal("0")
    )
    fees = _derive_fees(
        deal.uah_amount,
        deal.price,
        deal.direction,
        deal.ex_fee_usdt,
        bank_fees,
    )
    return DealResponse(
        **_deal_derived(fees).model_dump(),
        id=deal.id,
        ts=deal.ts,
        platform=deal.platform,
        direction=deal.direction,
        uah_amount=deal.uah_amount,
        price=deal.price,
        ex_fee_mode=deal.ex_fee_mode,
        ex_fee_custom=deal.ex_fee_custom,
        ex_fee_custom_unit=deal.ex_fee_custom_unit,
        settlement=deal.settlement,
        allocations=[
            DealAllocationResponse(
                card_id=row.card_id,
                amount=row.amount,
                fee=row.fee,
            )
            for row in allocations
        ],
        counterparty=deal.counterparty,
        memo=deal.memo,
        status=deal.status,
        voided_at=deal.voided_at,
        posted_at=deal.posted_at,
        version=deal.version,
        created_at=deal.created_at,
        updated_at=deal.updated_at,
    )


def _preview_response(body: DealCreate, prepared: PreparedDeal) -> DealPreviewResponse:
    input_fields = body.model_dump(exclude={"allocations"})
    preview_allocations = [
        AllocationInput(card_id=row.card_id, amount=row.amount, fee=row.fee)
        for row in prepared.allocations
    ]
    input_fields.update(
        {
            "uah_amount": prepared.uah_amount,
            "price": prepared.price,
            "ex_fee_custom": prepared.ex_fee_custom,
            "allocations": preview_allocations,
        }
    )
    return DealPreviewResponse(
        **input_fields,
        **_deal_derived(prepared.fees).model_dump(),
    )


def _same_input(existing: Deal, allocations: list[DealAllocation], body: DealCreate) -> bool:
    existing_allocations = sorted((row.card_id, row.amount, row.fee) for row in allocations)
    requested_allocations = sorted(
        (
            row.card_id,
            quantize_uah(row.amount),
            quantize_uah(row.fee),
        )
        for row in body.allocations
    )
    return (
        existing.ts == body.ts.astimezone(UTC)
        and existing.platform == body.platform
        and existing.direction == body.direction
        and existing.uah_amount == quantize_uah(body.uah_amount)
        and existing.price == quantize_price(body.price)
        and existing.ex_fee_mode == body.ex_fee_mode
        and existing.ex_fee_custom == quantize(body.ex_fee_custom, CUSTOM_FEE_QUANTUM)
        and existing.ex_fee_custom_unit == body.ex_fee_custom_unit
        and existing.settlement == body.settlement
        and existing.counterparty == body.counterparty
        and existing.memo == body.memo
        and existing_allocations == requested_allocations
    )


async def preview_deal(
    session: AsyncSession,
    user: CurrentUser,
    body: DealCreate,
    *,
    exclude_deal_id: UUID | None = None,
) -> DealPreviewResponse:
    _ = exclude_deal_id
    settings = await _settings(session, user.id)
    prepared = await _prepare_deal(session, user, body, settings)
    return _preview_response(body, prepared)


async def create_deal(
    session: AsyncSession,
    user: CurrentUser,
    body: DealCreate,
    idempotency_key: str | None,
) -> tuple[DealResponse, bool]:
    if idempotency_key:
        existing = await repo.get_deal_by_idempotency_key(session, user.id, idempotency_key)
        if existing is not None:
            existing_allocations = await repo.get_allocations(session, user.id, existing.id)
            if not _same_input(existing, existing_allocations, body):
                raise UnprocessableEntityError(
                    "idempotency_key_reuse",
                    "Idempotency-Key was already used with a different request body",
                )
            return _deal_response(existing, existing_allocations), False

    settings = await _settings(session, user.id)
    prepared = await _prepare_deal(session, user, body, settings)
    deal = Deal(
        owner_id=user.id,
        ts=body.ts.astimezone(UTC),
        platform=body.platform,
        direction=body.direction,
        uah_amount=prepared.uah_amount,
        price=prepared.price,
        ex_fee_mode=body.ex_fee_mode,
        ex_fee_custom=prepared.ex_fee_custom,
        ex_fee_custom_unit=body.ex_fee_custom_unit,
        ex_fee_usdt=prepared.ex_fee_usdt,
        settlement=body.settlement,
        counterparty=body.counterparty,
        memo=body.memo,
        idempotency_key=idempotency_key,
    )
    await repo.insert_deal(session, deal, prepared.allocations)
    record(
        session,
        actor=user.id,
        action="deal.create",
        target_type="deal",
        target_id=str(deal.id),
    )
    await session.commit()
    allocations = await repo.get_allocations(session, user.id, deal.id)
    return _deal_response(deal, allocations), True


async def get_deal(session: AsyncSession, user: CurrentUser, deal_id: UUID) -> DealResponse:
    deal = await repo.get_deal(session, user.id, deal_id)
    if deal is None:
        raise NotFoundError("deal_not_found", "Deal not found")
    allocations = await repo.get_allocations(session, user.id, deal.id)
    return _deal_response(deal, allocations)


def _encode_cursor(deal: Deal) -> str:
    raw = f"{deal.ts.astimezone(UTC).isoformat()}|{deal.id}"
    return base64.urlsafe_b64encode(raw.encode("utf-8")).decode("ascii").rstrip("=")


def _decode_cursor(cursor: str | None) -> tuple[datetime, UUID] | None:
    if cursor is None:
        return None
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        raw = base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8")
        timestamp, deal_id = raw.split("|", maxsplit=1)
        parsed = datetime.fromisoformat(timestamp)
        if parsed.tzinfo is None:
            raise ValueError("Cursor timestamp must be timezone-aware")
        return parsed.astimezone(UTC), UUID(deal_id)
    except (ValueError, UnicodeDecodeError, binascii.Error) as exc:
        raise BadRequestError("invalid_cursor", "Cursor is invalid") from exc


async def list_deals(
    session: AsyncSession,
    user: CurrentUser,
    *,
    from_ts: datetime | None,
    to_ts: datetime | None,
    platform: str | None,
    direction: str | None,
    card_id: UUID | None,
    query: str | None,
    include_voided: bool,
    limit: int,
    cursor: str | None,
) -> DealListResponse:
    if from_ts is not None and to_ts is not None and from_ts >= to_ts:
        raise BadRequestError("invalid_period", "from must be earlier than to")
    deals = await repo.list_deals(
        session,
        user.id,
        from_ts=from_ts,
        to_ts=to_ts,
        platform=platform,
        direction=direction,
        card_id=card_id,
        query=query,
        include_voided=include_voided,
        before=_decode_cursor(cursor),
        limit=limit + 1,
    )
    has_more = len(deals) > limit
    page = deals[:limit]
    allocations = await repo.get_allocations_for_deals(
        session,
        user.id,
        {deal.id for deal in page},
    )
    return DealListResponse(
        items=[_deal_response(deal, allocations[deal.id]) for deal in page],
        next_cursor=_encode_cursor(page[-1]) if has_more and page else None,
    )


async def patch_deal(
    session: AsyncSession,
    user: CurrentUser,
    deal_id: UUID,
    body: DealPatch,
    if_match: str | None,
) -> DealResponse:
    deal = await repo.get_deal(session, user.id, deal_id, for_update=True)
    if deal is None:
        raise NotFoundError("deal_not_found", "Deal not found")
    _require_version(if_match, deal.version)
    old_allocations = await repo.get_allocations(session, user.id, deal.id)
    merged = {
        "ts": deal.ts,
        "platform": deal.platform,
        "direction": deal.direction,
        "uah_amount": deal.uah_amount,
        "price": deal.price,
        "ex_fee_mode": deal.ex_fee_mode,
        "ex_fee_custom": deal.ex_fee_custom,
        "ex_fee_custom_unit": deal.ex_fee_custom_unit,
        "settlement": deal.settlement,
        "allocations": [
            {"card_id": row.card_id, "amount": row.amount, "fee": row.fee}
            for row in old_allocations
        ],
        "counterparty": deal.counterparty,
        "memo": deal.memo,
    }
    merged.update(body.model_dump(exclude_unset=True))
    new_body = DealCreate.model_validate(merged)
    settings = await _settings(session, user.id)
    prepared = await _prepare_deal(session, user, new_body, settings)
    deal.ts = new_body.ts.astimezone(UTC)
    deal.platform = new_body.platform
    deal.direction = new_body.direction
    deal.uah_amount = prepared.uah_amount
    deal.price = prepared.price
    deal.ex_fee_mode = new_body.ex_fee_mode
    deal.ex_fee_custom = prepared.ex_fee_custom
    deal.ex_fee_custom_unit = new_body.ex_fee_custom_unit
    deal.ex_fee_usdt = prepared.ex_fee_usdt
    deal.settlement = new_body.settlement
    deal.counterparty = new_body.counterparty
    deal.memo = new_body.memo
    deal.version += 1
    if "allocations" in body.model_fields_set:
        await repo.replace_allocations(session, user.id, deal.id, prepared.allocations)
    record(session, actor=user.id, action="deal.update", target_type="deal", target_id=str(deal.id))
    await session.commit()
    await session.refresh(deal)
    allocations = await repo.get_allocations(session, user.id, deal.id)
    return _deal_response(deal, allocations)


async def set_deal_status(
    session: AsyncSession,
    user: CurrentUser,
    deal_id: UUID,
    if_match: str | None,
    *,
    status: Literal["active", "void"],
) -> DealResponse:
    deal = await repo.get_deal(session, user.id, deal_id, for_update=True)
    if deal is None:
        raise NotFoundError("deal_not_found", "Deal not found")
    _require_version(if_match, deal.version)
    if deal.status != status:
        deal.status = status
        deal.voided_at = datetime.now(UTC) if status == "void" else None
        deal.version += 1
        record(
            session,
            actor=user.id,
            action="deal.void" if status == "void" else "deal.restore",
            target_type="deal",
            target_id=str(deal.id),
        )
        await session.commit()
        await session.refresh(deal)
    allocations = await repo.get_allocations(session, user.id, deal.id)
    return _deal_response(deal, allocations)
