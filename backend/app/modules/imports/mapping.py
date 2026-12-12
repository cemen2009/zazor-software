"""Convert legacy ``DataState`` and ``zazor-export-v2`` payloads into one neutral bundle.

Pure code (no DB access): validation that needs nothing but the payload happens here and
invalid items are skipped *with a report entry* — amounts are never altered silently.
"""

from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from app.domain.banks import canonical_bank
from app.domain.fees import quantity_usdt
from app.domain.money import quantize_uah
from app.modules.imports.schemas import (
    ExportV2,
    LegacyCard,
    LegacyData,
    LegacyDeal,
    SkippedItem,
)

ZERO = Decimal("0")


@dataclass
class GroupSpec:
    key: str
    kind: str
    bank: str
    daily_limit: Decimal
    monthly_limit: Decimal
    daily_ops: int
    monthly_ops: int
    warn_pct: int


@dataclass
class CardSpec:
    ref: str
    group_key: str
    bank: str
    nickname: str | None
    last4: str
    is_fop: bool
    status: str
    block_reason: str | None
    frozen_amount: Decimal
    frozen_reason: str | None
    max_single: Decimal | None
    default_fee_pct: Decimal
    default_fee_fixed: Decimal
    notes: str | None
    created_at: datetime | None


@dataclass
class CheckpointSpec:
    card_ref: str | None
    platform: str | None
    amount: Decimal
    as_of: datetime


@dataclass
class AllocationSpec:
    card_ref: str
    amount: Decimal
    fee: Decimal


@dataclass
class DealSpec:
    ref: str
    ts: datetime
    platform: str
    direction: str
    uah_amount: Decimal
    price: Decimal
    ex_fee_mode: str
    ex_fee_custom: Decimal
    ex_fee_custom_unit: str
    ex_fee_usdt: Decimal
    settlement: str
    allocations: list[AllocationSpec]
    counterparty: str | None
    memo: str | None
    status: str
    voided_at: datetime | None
    posted_at: datetime


@dataclass
class ExpenseSpec:
    ref: str
    date: date
    bank: str
    card_ref: str | None
    category: str
    amount: Decimal
    note: str | None
    posted_at: datetime


@dataclass
class PlanSpec:
    date: date
    card_ref: str
    amount: Decimal
    comment: str | None
    done: bool


@dataclass
class Bundle:
    format: str
    settings: dict[str, object]
    groups: list[GroupSpec] = field(default_factory=list)
    cards: list[CardSpec] = field(default_factory=list)
    checkpoints: list[CheckpointSpec] = field(default_factory=list)
    deals: list[DealSpec] = field(default_factory=list)
    expenses: list[ExpenseSpec] = field(default_factory=list)
    plans: list[PlanSpec] = field(default_factory=list)
    notes: dict[date, str] = field(default_factory=dict)
    skipped: list[SkippedItem] = field(default_factory=list)

    def skip(self, entity: str, ref: str, reason: str) -> None:
        self.skipped.append(SkippedItem(entity=entity, id=ref, reason=reason))


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


def _last4(card: LegacyCard) -> str:
    for source in (card.last4, card.number):
        cleaned = "".join(ch for ch in (source or "") if ch.isalnum()).upper()
        if len(cleaned) >= 4:
            return cleaned[-4:]
    return "0000"


def _text(value: str | None) -> str | None:
    return value if value else None


def _limits(card: LegacyCard) -> tuple[Decimal, Decimal, int, int, int]:
    return (
        quantize_uah(card.daily_limit),
        quantize_uah(card.monthly_limit),
        card.daily_ops,
        card.monthly_ops,
        card.warn_pct,
    )


def legacy_bundle(data: LegacyData, *, timezone_name: str, now: datetime) -> Bundle:
    bundle = Bundle(
        format="legacy",
        settings={
            "usdt_rate": data.settings.usdt_rate,
            "start_capital": quantize_uah(data.settings.start_capital),
            "turnover_mode": data.settings.turnover_mode,
            "maker_pct": data.settings.maker_pct,
            "taker_usdt": data.settings.taker_usdt,
            "platforms": list(
                dict.fromkeys(p.strip() for p in data.settings.platforms if p.strip())
            )
            or ["Binance"],
            "theme": data.settings.theme,
        },
    )
    # Limit groups: bank cards share one group per canonical bank; limits come from the first
    # non-archived card of the group (else the first card). Every FOP account has its own group.
    seen_ids: set[str] = set()
    cards: list[tuple[LegacyCard, str]] = []
    for card in data.cards:
        if card.id in seen_ids:
            bundle.skip("card", card.id, "duplicate id")
            continue
        seen_ids.add(card.id)
        cards.append((card, canonical_bank(card.bank)))
    lead: dict[str, LegacyCard] = {}
    for card, bank in cards:
        if not card.is_fop and card.status != "archived":
            lead.setdefault(bank, card)
    for card, bank in cards:
        if not card.is_fop:
            lead.setdefault(bank, card)
    for bank, card in lead.items():
        daily, monthly, dops, mops, warn = _limits(card)
        bundle.groups.append(
            GroupSpec(f"bank:{bank}", "bank", bank, daily, monthly, dops, mops, warn)
        )
    for card, bank in cards:
        if card.is_fop:
            key = f"fop:{card.id}"
            daily, monthly, dops, mops, warn = _limits(card)
            bundle.groups.append(GroupSpec(key, "fop", bank, daily, monthly, dops, mops, warn))
        else:
            key = f"bank:{bank}"
        set_at = _aware(card.balance_set_at or card.created_at or now)
        bundle.cards.append(
            CardSpec(
                ref=card.id,
                group_key=key,
                bank=bank,
                nickname=_text(card.nickname),
                last4=_last4(card),
                is_fop=card.is_fop,
                status=card.status,
                block_reason=_text(card.block_reason),
                frozen_amount=quantize_uah(card.frozen),
                frozen_reason=_text(card.frozen_reason),
                max_single=quantize_uah(card.max_single) if card.max_single else None,
                default_fee_pct=card.default_fee_pct,
                default_fee_fixed=quantize_uah(card.default_fee_fixed),
                notes=_text(card.notes),
                created_at=_aware(card.created_at) if card.created_at else set_at,
            )
        )
        bundle.checkpoints.append(CheckpointSpec(card.id, None, card.balance_base, set_at))
    for platform, balance in data.settings.exchange_balances.items():
        if platform.strip():
            bundle.checkpoints.append(
                CheckpointSpec(None, platform.strip(), balance.base, _aware(balance.set_at))
            )

    card_refs = {card.ref for card in bundle.cards}
    card_bank = {card.ref: card.bank for card in bundle.cards}
    seen_deals: set[str] = set()
    for deal in data.deals:
        reason = _legacy_deal_problem(deal, card_refs, seen_deals)
        if reason is not None:
            bundle.skip("deal", deal.id, reason)
            continue
        seen_deals.add(deal.id)
        ts = _aware(deal.ts)
        bundle.deals.append(
            DealSpec(
                ref=deal.id,
                ts=ts,
                platform=deal.platform,
                direction=deal.direction,
                uah_amount=quantize_uah(deal.uah),
                price=deal.price,
                ex_fee_mode=deal.ex_fee_mode,
                ex_fee_custom=deal.ex_fee_custom,
                ex_fee_custom_unit=deal.ex_fee_custom_unit,
                ex_fee_usdt=deal.ex_fee,
                settlement=deal.settlement,
                allocations=[
                    AllocationSpec(a.card_id, quantize_uah(a.amount), quantize_uah(a.fee))
                    for a in deal.allocations
                ]
                if deal.settlement == "cards"
                else [],
                counterparty=_text(deal.counterparty),
                memo=_text(deal.memo),
                status="active",
                voided_at=None,
                posted_at=_aware(deal.created_at) if deal.created_at else ts,
            )
        )

    tz = ZoneInfo(timezone_name)
    for expense in data.expenses:
        if expense.amount < 0:
            bundle.skip("expense", expense.id, "negative amount")
            continue
        card_ref = expense.card_id if expense.card_id in card_refs else None
        bank_source = expense.bank or (card_bank.get(card_ref) if card_ref else None)
        if not bank_source:
            bundle.skip("expense", expense.id, "no bank and no known card")
            continue
        # Legacy rule was "expense date >= checkpoint day"; posting at the end of the local day
        # (capped at import time) keeps that behaviour under the posted_at rule (DESIGN §8.6).
        end_of_day = datetime.combine(expense.date + timedelta(days=1), time.min, tzinfo=tz)
        posted = min(end_of_day - timedelta(microseconds=1), now)
        bundle.expenses.append(
            ExpenseSpec(
                ref=expense.id,
                date=expense.date,
                bank=canonical_bank(bank_source),
                card_ref=card_ref,
                category=expense.category,
                amount=quantize_uah(expense.amount),
                note=_text(expense.note),
                posted_at=posted,
            )
        )

    for key, cell in data.plans.items():
        day_text, _, card_ref = key.partition("|")
        try:
            day = date.fromisoformat(day_text)
        except ValueError:
            bundle.skip("plan", key, "invalid date in key")
            continue
        if card_ref not in card_refs:
            bundle.skip("plan", key, "unknown card")
            continue
        comment = (cell.comment or "").strip()
        if cell.amount < 0:
            bundle.skip("plan", key, "negative amount")
            continue
        if cell.amount == 0 and not comment:
            continue
        bundle.plans.append(
            PlanSpec(
                day, card_ref, quantize_uah(cell.amount), cell.comment or None, bool(cell.done)
            )
        )

    for day_text, note in data.warm_notes.items():
        try:
            day = date.fromisoformat(day_text)
        except ValueError:
            bundle.skip("warmNote", day_text, "invalid date")
            continue
        if note.strip():
            bundle.notes[day] = note
    return bundle


def _legacy_deal_problem(deal: LegacyDeal, card_refs: set[str], seen: set[str]) -> str | None:
    if deal.id in seen:
        return "duplicate id"
    if deal.uah <= 0:
        return "uah must be > 0"
    if deal.price <= 0:
        return "price must be > 0"
    if deal.direction == "buy" and quantity_usdt(deal.uah, deal.price) - deal.ex_fee <= 0:
        return "exchange fee exceeds amount"
    if deal.settlement == "transit":
        if deal.allocations:
            return "transit deal has allocations"
        return None
    if not deal.allocations:
        return "card settlement without allocations"
    for allocation in deal.allocations:
        if allocation.card_id not in card_refs:
            return "allocation references unknown card"
        if allocation.amount <= 0 or allocation.fee < 0:
            return "invalid allocation amount or fee"
    total = quantize_uah(sum((a.amount for a in deal.allocations), ZERO))
    if total != quantize_uah(deal.uah):
        return "allocation sum does not match uah amount"
    return None


def v2_bundle(data: ExportV2) -> Bundle:
    bundle = Bundle(format="zazor-export-v2", settings=data.settings.model_dump())
    for group in data.limit_groups:
        bundle.groups.append(
            GroupSpec(
                str(group.id),
                group.kind,
                group.bank,
                group.daily_limit,
                group.monthly_limit,
                group.daily_ops,
                group.monthly_ops,
                group.warn_pct,
            )
        )
    group_keys = {group.key for group in bundle.groups}
    for card in data.cards:
        if str(card.limit_group_id) not in group_keys:
            bundle.skip("card", str(card.id), "unknown limit group")
            continue
        bundle.cards.append(
            CardSpec(
                ref=str(card.id),
                group_key=str(card.limit_group_id),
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
                created_at=card.created_at,
            )
        )
    refs = {card.ref for card in bundle.cards}
    for checkpoint in data.balance_checkpoints:
        card_ref = str(checkpoint.card_id) if checkpoint.card_id else None
        if checkpoint.subject_type == "card" and card_ref not in refs:
            bundle.skip("balanceCheckpoint", card_ref or "?", "unknown card")
            continue
        if checkpoint.subject_type == "exchange" and not checkpoint.platform:
            bundle.skip("balanceCheckpoint", "?", "exchange checkpoint without platform")
            continue
        bundle.checkpoints.append(
            CheckpointSpec(
                card_ref if checkpoint.subject_type == "card" else None,
                checkpoint.platform if checkpoint.subject_type == "exchange" else None,
                checkpoint.amount,
                checkpoint.as_of,
            )
        )
    for deal in data.deals:
        allocations = [AllocationSpec(str(a.card_id), a.amount, a.fee) for a in deal.allocations]
        if any(a.card_ref not in refs for a in allocations):
            bundle.skip("deal", str(deal.id), "allocation references unknown card")
            continue
        if deal.settlement == "cards" and (
            not allocations or sum((a.amount for a in allocations), ZERO) != deal.uah_amount
        ):
            bundle.skip("deal", str(deal.id), "allocation sum does not match uah amount")
            continue
        bundle.deals.append(
            DealSpec(
                ref=str(deal.id),
                ts=deal.ts,
                platform=deal.platform,
                direction=deal.direction,
                uah_amount=deal.uah_amount,
                price=deal.price,
                ex_fee_mode=deal.ex_fee_mode,
                ex_fee_custom=deal.ex_fee_custom,
                ex_fee_custom_unit=deal.ex_fee_custom_unit,
                ex_fee_usdt=deal.ex_fee_usdt,
                settlement=deal.settlement,
                allocations=allocations if deal.settlement == "cards" else [],
                counterparty=deal.counterparty,
                memo=deal.memo,
                status=deal.status,
                voided_at=deal.voided_at,
                posted_at=deal.posted_at,
            )
        )
    for expense in data.expenses:
        card_ref = (
            str(expense.card_id) if expense.card_id and str(expense.card_id) in refs else None
        )
        bundle.expenses.append(
            ExpenseSpec(
                str(expense.id),
                expense.date,
                expense.bank,
                card_ref,
                expense.category,
                expense.amount,
                expense.note,
                expense.posted_at,
            )
        )
    for plan in data.plans:
        if str(plan.card_id) not in refs:
            bundle.skip("plan", f"{plan.date}|{plan.card_id}", "unknown card")
            continue
        bundle.plans.append(
            PlanSpec(plan.date, str(plan.card_id), plan.amount, plan.comment, plan.done)
        )
    for note in data.warm_notes:
        if note.note.strip():
            bundle.notes[note.date] = note.note
    return bundle
