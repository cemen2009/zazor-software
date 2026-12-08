from datetime import UTC, datetime
from decimal import Decimal
from typing import cast
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.deps import CurrentUser
from app.domain.banks import canonical_bank
from app.domain.limits import TurnoverMode
from app.errors import (
    ConflictError,
    NotFoundError,
    PreconditionFailedError,
    PreconditionRequiredError,
)
from app.modules.audit.service import record
from app.modules.cards import repo
from app.modules.cards.limits import GroupUsage, aggregate_group_usage, card_usage_tone
from app.modules.cards.models import Card, LimitGroup
from app.modules.cards.schemas import (
    BalanceUpdate,
    CardCreate,
    CardPatch,
    CardResponse,
    LimitGroupPatch,
    LimitGroupResponse,
)
from app.modules.settings.repo import get_settings


def _card_response(card: Card, group: LimitGroup, usage: GroupUsage) -> CardResponse:
    return CardResponse(
        id=card.id,
        bank=card.bank,
        nickname=card.nickname,
        last4=card.last4,
        is_fop=card.is_fop,
        status=card.status,
        block_reason=card.block_reason,
        frozen_amount=card.frozen_amount,
        frozen_reason=card.frozen_reason,
        max_single=card.max_single,
        default_fee_pct=card.default_fee_pct,
        default_fee_fixed=card.default_fee_fixed,
        notes=card.notes,
        version=card.version,
        created_at=card.created_at,
        limit_group=LimitGroupResponse.model_validate(group),
        balance=None,
        usage={
            "day": {"turnover": usage.day.turnover, "ops": usage.day.ops},
            "month": {"turnover": usage.month.turnover, "ops": usage.month.ops},
        },
        tone=card_usage_tone(usage, group),
    )


def _require_version(if_match: str | None, version: int) -> None:
    if if_match is None:
        raise PreconditionRequiredError()
    try:
        expected = int(if_match.strip().removeprefix("W/").strip('"'))
    except ValueError as exc:
        raise PreconditionFailedError() from exc
    if expected != version:
        raise PreconditionFailedError()


async def list_cards(
    session: AsyncSession,
    user: CurrentUser,
    include_archived: bool,
) -> list[CardResponse]:
    rows = await repo.list_cards(session, user.id, include_archived)
    settings = await get_settings(session, user.id)
    if settings is None:
        raise RuntimeError("User settings are missing")
    groups = list({group.id: group for _, group in rows}.values())
    usage_by_group = await aggregate_group_usage(
        session,
        user.id,
        groups,
        datetime.now(UTC),
        timezone_name=user.timezone,
        mode=cast(TurnoverMode, settings.turnover_mode),
    )
    return [
        _card_response(card, group, usage_by_group[group.id])
        for card, group in rows
    ]


async def get_card(session: AsyncSession, user: CurrentUser, card_id: UUID) -> CardResponse:
    row = await repo.get_card(session, user.id, card_id)
    if row is None:
        raise NotFoundError("card_not_found", "Card not found")
    usage = (await list_cards(session, user, include_archived=True))
    return next(card for card in usage if card.id == card_id)


async def create_card(
    session: AsyncSession,
    user: CurrentUser,
    body: CardCreate,
) -> CardResponse:
    values = body.model_dump(
        exclude={
            "bank",
            "is_fop",
            "daily_limit",
            "monthly_limit",
            "daily_ops",
            "monthly_ops",
            "warn_pct",
            "initial_balance",
        }
    )
    bank = canonical_bank(body.bank)
    card, group = await repo.create_card(
        session,
        owner_id=user.id,
        bank=bank,
        is_fop=body.is_fop,
        daily_limit=body.daily_limit,
        monthly_limit=body.monthly_limit,
        daily_ops=body.daily_ops,
        monthly_ops=body.monthly_ops,
        warn_pct=body.warn_pct,
        initial_balance=body.initial_balance,
        card_values=values,
    )
    record(
        session,
        actor=user.id,
        action="card.create",
        target_type="card",
        target_id=str(card.id),
    )
    await session.commit()
    await session.refresh(card)
    await session.refresh(group)
    return _card_response(card, group, GroupUsage(day=Usage(Decimal("0"), 0), month=Usage(Decimal("0"), 0)))


async def patch_card(
    session: AsyncSession,
    user: CurrentUser,
    card_id: UUID,
    body: CardPatch,
    if_match: str | None,
) -> CardResponse:
    row = await repo.get_card(session, user.id, card_id, for_update=True)
    if row is None:
        raise NotFoundError("card_not_found", "Card not found")
    card, group = row
    _require_version(if_match, card.version)
    for field, value in body.model_dump(exclude_unset=True).items():
        if field != "status" or value is not None:
            setattr(card, field, value)
    card.version += 1
    record(
        session,
        actor=user.id,
        action="card.update",
        target_type="card",
        target_id=str(card.id),
    )
    await session.commit()
    await session.refresh(card)
    cards = await list_cards(session, user, include_archived=True)
    return next(updated for updated in cards if updated.id == card_id)


async def delete_card(
    session: AsyncSession,
    user: CurrentUser,
    card_id: UUID,
    if_match: str | None,
) -> None:
    row = await repo.get_card(session, user.id, card_id, for_update=True)
    if row is None:
        raise NotFoundError("card_not_found", "Card not found")
    card, _group = row
    _require_version(if_match, card.version)
    if await repo.has_allocations(session, user.id, card.id):
        raise ConflictError("card_has_deals", "Card has deal history and cannot be deleted")
    await session.delete(card)
    record(
        session,
        actor=user.id,
        action="card.delete",
        target_type="card",
        target_id=str(card.id),
    )
    await session.commit()


async def set_card_balance(
    session: AsyncSession,
    user: CurrentUser,
    card_id: UUID,
    body: BalanceUpdate,
    if_match: str | None,
) -> CardResponse:
    row = await repo.get_card(session, user.id, card_id, for_update=True)
    if row is None:
        raise NotFoundError("card_not_found", "Card not found")
    card, group = row
    _require_version(if_match, card.version)
    await repo.add_balance_checkpoint(session, user.id, card.id, body.amount)
    card.version += 1
    await session.commit()
    await session.refresh(card)
    return _card_response(card, group)


async def patch_limit_group(
    session: AsyncSession,
    user: CurrentUser,
    group_id: UUID,
    body: LimitGroupPatch,
    if_match: str | None,
) -> LimitGroupResponse:
    group = await repo.get_limit_group(session, user.id, group_id, for_update=True)
    if group is None:
        raise NotFoundError("limit_group_not_found", "Limit group not found")
    _require_version(if_match, group.version)
    for field, value in body.model_dump(exclude_unset=True, exclude_none=True).items():
        setattr(group, field, value)
    group.version += 1
    await session.commit()
    await session.refresh(group)
    return LimitGroupResponse.model_validate(group)
