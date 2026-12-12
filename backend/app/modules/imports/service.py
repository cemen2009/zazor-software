import json
import logging
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.deps import CurrentUser
from app.errors import AppError, ConflictError
from app.modules.audit.service import record
from app.modules.cards.models import BalanceCheckpoint, Card, LimitGroup
from app.modules.deals.models import Deal, DealAllocation
from app.modules.imports import repo
from app.modules.imports.mapping import Bundle, legacy_bundle, v2_bundle
from app.modules.imports.schemas import (
    ExportAllocation,
    ExportCard,
    ExportCheckpoint,
    ExportDeal,
    ExportExpense,
    ExportLimitGroup,
    ExportNote,
    ExportPlan,
    ExportSettings,
    ExportV2,
    ImportReport,
    LegacyData,
)
from app.modules.plans.models import Plan, WarmNote
from app.modules.settings.repo import get_or_create_settings
from app.modules.warmup.models import Expense

logger = logging.getLogger(__name__)
MAX_IMPORT_BYTES = 5 * 1024 * 1024
DEMO_PATH = Path(__file__).resolve().parents[2] / "seed" / "demo.json"


class PayloadTooLargeError(AppError):
    def __init__(self) -> None:
        super().__init__(413, "payload_too_large", "Payload Too Large", "Import is limited to 5 MB")


class ImportValidationError(AppError):
    def __init__(self, errors: list[Mapping[str, str]]) -> None:
        super().__init__(
            422, "invalid_import", "Unprocessable Entity", "Import file is invalid", errors[:50]
        )


def parse_payload(raw: bytes) -> dict[str, Any]:
    if len(raw) > MAX_IMPORT_BYTES:
        raise PayloadTooLargeError()
    try:
        value = json.loads(raw, parse_float=Decimal, parse_constant=_reject_constant)
    except (ValueError, RecursionError, UnicodeDecodeError) as exc:
        raise ImportValidationError([{"field": "", "message": "Body is not valid JSON"}]) from exc
    if not isinstance(value, dict):
        raise ImportValidationError([{"field": "", "message": "Top-level value must be an object"}])
    # Raw zustand persist blob: {"state": {...}, "version": 2}
    if set(value) <= {"state", "version"} and isinstance(value.get("state"), dict):
        value = value["state"]
    result: dict[str, Any] = value
    return result


def _reject_constant(name: str) -> Any:
    raise ValueError(f"Unsupported JSON constant {name}")


def build_bundle(payload: dict[str, Any], *, timezone_name: str) -> Bundle:
    try:
        if payload.get("format") == "zazor-export-v2":
            return v2_bundle(ExportV2.model_validate(payload))
        legacy = LegacyData.model_validate(payload)
    except ValidationError as exc:
        raise ImportValidationError(
            [
                {"field": ".".join(str(p) for p in error["loc"]), "message": error["msg"]}
                for error in exc.errors()
            ]
        ) from exc
    return legacy_bundle(legacy, timezone_name=timezone_name, now=datetime.now(UTC))


async def _write_bundle(session: AsyncSession, owner_id: UUID, bundle: Bundle) -> None:
    settings = await get_or_create_settings(session, owner_id)
    for field, value in bundle.settings.items():
        setattr(settings, field, value)

    groups: dict[str, LimitGroup] = {}
    for spec in bundle.groups:
        group = LimitGroup(
            owner_id=owner_id,
            kind=spec.kind,
            bank=spec.bank,
            daily_limit=spec.daily_limit,
            monthly_limit=spec.monthly_limit,
            daily_ops=spec.daily_ops,
            monthly_ops=spec.monthly_ops,
            warn_pct=spec.warn_pct,
        )
        session.add(group)
        groups[spec.key] = group
    await session.flush()

    cards: dict[str, Card] = {}
    for card_spec in bundle.cards:
        card = Card(
            owner_id=owner_id,
            limit_group_id=groups[card_spec.group_key].id,
            bank=card_spec.bank,
            nickname=card_spec.nickname,
            last4=card_spec.last4,
            is_fop=card_spec.is_fop,
            status=card_spec.status,
            block_reason=card_spec.block_reason,
            frozen_amount=card_spec.frozen_amount,
            frozen_reason=card_spec.frozen_reason,
            max_single=card_spec.max_single,
            default_fee_pct=card_spec.default_fee_pct,
            default_fee_fixed=card_spec.default_fee_fixed,
            notes=card_spec.notes,
        )
        if card_spec.created_at is not None:
            card.created_at = card_spec.created_at
        session.add(card)
        cards[card_spec.ref] = card
    await session.flush()

    for checkpoint in bundle.checkpoints:
        session.add(
            BalanceCheckpoint(
                owner_id=owner_id,
                subject_type="card" if checkpoint.card_ref else "exchange",
                card_id=cards[checkpoint.card_ref].id if checkpoint.card_ref else None,
                platform=checkpoint.platform,
                amount=checkpoint.amount,
                as_of=checkpoint.as_of,
            )
        )
    for deal_spec in bundle.deals:
        deal = Deal(
            owner_id=owner_id,
            ts=deal_spec.ts,
            platform=deal_spec.platform,
            direction=deal_spec.direction,
            uah_amount=deal_spec.uah_amount,
            price=deal_spec.price,
            ex_fee_mode=deal_spec.ex_fee_mode,
            ex_fee_custom=deal_spec.ex_fee_custom,
            ex_fee_custom_unit=deal_spec.ex_fee_custom_unit,
            ex_fee_usdt=deal_spec.ex_fee_usdt,
            settlement=deal_spec.settlement,
            counterparty=deal_spec.counterparty,
            memo=deal_spec.memo,
            status=deal_spec.status,
            voided_at=deal_spec.voided_at,
            posted_at=deal_spec.posted_at,
        )
        session.add(deal)
        await session.flush()
        session.add_all(
            DealAllocation(
                deal_id=deal.id,
                owner_id=owner_id,
                card_id=cards[allocation.card_ref].id,
                amount=allocation.amount,
                fee=allocation.fee,
            )
            for allocation in deal_spec.allocations
        )
    for expense in bundle.expenses:
        session.add(
            Expense(
                owner_id=owner_id,
                date=expense.date,
                bank=expense.bank,
                card_id=cards[expense.card_ref].id if expense.card_ref else None,
                category=expense.category,
                amount=expense.amount,
                note=expense.note,
                posted_at=expense.posted_at,
            )
        )
    for plan in bundle.plans:
        session.add(
            Plan(
                owner_id=owner_id,
                date=plan.date,
                card_id=cards[plan.card_ref].id,
                amount=plan.amount,
                comment=plan.comment,
                done=plan.done,
            )
        )
    for day, note in bundle.notes.items():
        session.add(WarmNote(owner_id=owner_id, date=day, note=note))
    await session.flush()


def _report(bundle: Bundle, *, dry_run: bool, replaced: bool) -> ImportReport:
    return ImportReport(
        format="zazor-export-v2" if bundle.format == "zazor-export-v2" else "legacy",
        dry_run=dry_run,
        replaced=replaced,
        cards=len(bundle.cards),
        deals=len(bundle.deals),
        expenses=len(bundle.expenses),
        plans=len(bundle.plans),
        notes=len(bundle.notes),
        skipped=bundle.skipped,
    )


async def import_data(
    session: AsyncSession,
    user: CurrentUser,
    raw: bytes,
    *,
    dry_run: bool,
    replace: bool,
) -> ImportReport:
    bundle = build_bundle(parse_payload(raw), timezone_name=user.timezone)
    has_data = await repo.has_domain_data(session, user.id)
    report = _report(bundle, dry_run=dry_run, replaced=has_data and replace)
    if dry_run:
        return report
    if has_data and not replace:
        raise ConflictError("user_has_data", "Account already has data; pass replace=true")
    # One transaction: delete (if replacing) + write + audit; any failure rolls everything back.
    if has_data:
        await repo.delete_domain_data(session, user.id)
    await _write_bundle(session, user.id, bundle)
    record(
        session,
        actor=user.id,
        action="import.legacy",
        target_type="user",
        target_id=str(user.id),
        meta={
            "format": report.format,
            "replaced": report.replaced,
            "cards": report.cards,
            "deals": report.deals,
            "skipped": len(report.skipped),
        },
    )
    await session.commit()
    return report


def _shift_to_today(payload: dict[str, Any], timezone_name: str) -> dict[str, Any]:
    """The demo file is a snapshot; move every date so its latest deal lands on today."""
    from zoneinfo import ZoneInfo

    deals = payload.get("deals") or []
    if not deals:
        return payload
    latest = max(datetime.fromisoformat(str(d["ts"]).replace("Z", "+00:00")) for d in deals)
    tz = ZoneInfo(timezone_name)
    days = (datetime.now(tz).date() - latest.astimezone(tz).date()).days
    if days <= 0:
        return payload
    delta = timedelta(days=days)

    def shift_ts(value: str) -> str:
        return (datetime.fromisoformat(value.replace("Z", "+00:00")) + delta).isoformat()

    def shift_day(value: str) -> str:
        return (datetime.fromisoformat(value) + delta).date().isoformat()

    for card in payload.get("cards", []):
        for key in ("balanceSetAt", "createdAt"):
            if card.get(key):
                card[key] = shift_ts(card[key])
    for deal in deals:
        deal["ts"] = shift_ts(deal["ts"])
        if deal.get("createdAt"):
            deal["createdAt"] = shift_ts(deal["createdAt"])
    for expense in payload.get("expenses", []):
        expense["date"] = shift_day(expense["date"])
    payload["plans"] = {
        f"{shift_day(key.split('|')[0])}|{key.split('|', 1)[1]}": cell
        for key, cell in (payload.get("plans") or {}).items()
    }
    payload["warmNotes"] = {
        shift_day(key): note for key, note in (payload.get("warmNotes") or {}).items()
    }
    for balance in (payload.get("settings") or {}).get("exchangeBalances", {}).values():
        balance["setAt"] = shift_ts(balance["setAt"])
    return payload


async def seed_demo_data(session: AsyncSession, owner_id: UUID, timezone_name: str) -> bool:
    """Give the superadmin the demo dataset once (no-op if they have cards or deals)."""
    if await repo.count_cards_and_deals(session, owner_id) > 0:
        return False
    if not DEMO_PATH.exists():
        logger.warning("Demo dataset %s is missing; skipping demo seed", DEMO_PATH)
        return False
    payload = _shift_to_today(parse_payload(DEMO_PATH.read_bytes()), timezone_name)
    bundle = build_bundle(payload, timezone_name=timezone_name)
    await _write_bundle(session, owner_id, bundle)
    record(session, actor=owner_id, action="import.legacy", meta={"source": "demo"})
    return True


async def export_data(session: AsyncSession, user: CurrentUser) -> ExportV2:
    settings = await get_or_create_settings(session, user.id)
    await session.commit()
    groups, cards, checkpoints, deals, allocations, expenses, plans, notes = await repo.export_rows(
        session, user.id
    )
    by_deal: dict[UUID, list[ExportAllocation]] = {}
    for allocation in allocations:
        by_deal.setdefault(allocation.deal_id, []).append(
            ExportAllocation(
                card_id=allocation.card_id, amount=allocation.amount, fee=allocation.fee
            )
        )
    return ExportV2(
        format="zazor-export-v2",
        exported_at=datetime.now(UTC),
        settings=ExportSettings.model_validate(settings),
        limit_groups=[ExportLimitGroup.model_validate(group) for group in groups],
        cards=[ExportCard.model_validate(card) for card in cards],
        balance_checkpoints=[ExportCheckpoint.model_validate(row) for row in checkpoints],
        deals=[
            ExportDeal.model_validate(
                {
                    **{c: getattr(deal, c) for c in ExportDeal.model_fields if c != "allocations"},
                    "allocations": by_deal.get(deal.id, []),
                }
            )
            for deal in deals
        ],
        expenses=[ExportExpense.model_validate(row) for row in expenses],
        plans=[ExportPlan.model_validate(row) for row in plans],
        warm_notes=[ExportNote.model_validate(row) for row in notes],
    )
