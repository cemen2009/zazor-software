import ast
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal, getcontext
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from app.domain.banks import BANKS, canonical_bank
from app.domain.fees import calculate_deal_fees, exchange_fee_usdt, quantity_usdt
from app.domain.limits import (
    UsageAllocation,
    calculate_usage,
    direction_counts,
    limit_tone,
    overall_tone,
)
from app.domain.money import (
    PRICE_QUANTUM,
    RATE_QUANTUM,
    UAH_QUANTUM,
    USDT_QUANTUM,
    money_context,
    quantize,
    quantize_price,
    quantize_rate,
    quantize_uah,
    quantize_usdt,
    to_decimal,
)
from app.domain.stats import DealStat, compute_stats
from app.domain.time import day_bounds, month_bounds


def test_decimal_construction_context_and_quantization() -> None:
    assert to_decimal("12.50") == Decimal("12.50")
    assert to_decimal(7) == Decimal(7)
    original_precision = getcontext().prec
    with money_context() as context:
        assert context.prec == 38
        assert context.rounding == ROUND_HALF_UP
    assert getcontext().prec == original_precision

    assert quantize(Decimal("1.005"), UAH_QUANTUM) == Decimal("1.01")
    assert quantize(Decimal("-1.005"), UAH_QUANTUM) == Decimal("-1.01")
    assert quantize_uah(Decimal("19.994")) == Decimal("19.99")
    assert quantize_price(Decimal("2.1234567")) == Decimal("2.123457")
    assert quantize_usdt(Decimal("0.12345678906")) == Decimal("0.1234567891")
    assert quantize_rate(Decimal("41.6543215")) == Decimal("41.654322")
    assert PRICE_QUANTUM == Decimal("0.000001")
    assert RATE_QUANTUM == Decimal("0.000001")
    assert USDT_QUANTUM == Decimal("0.0000000001")


@pytest.mark.parametrize(
    ("day", "hours"),
    [
        (date(2025, 3, 30), 23),
        (date(2025, 10, 26), 25),
        (date(2025, 2, 1), 24),
    ],
)
def test_kyiv_day_bounds_are_dst_safe(day: date, hours: int) -> None:
    start, end = day_bounds(day)
    assert start.tzinfo == UTC
    assert end.tzinfo == UTC
    assert (end - start) == timedelta(hours=hours)
    assert start.astimezone(ZoneInfo("Europe/Kyiv")).date() == day
    assert end.astimezone(ZoneInfo("Europe/Kyiv")).date() == day + timedelta(days=1)


def test_day_bounds_convert_aware_datetimes_and_reject_naive_values() -> None:
    start, _ = day_bounds(datetime(2025, 3, 29, 22, 30, tzinfo=UTC))
    assert start.astimezone(ZoneInfo("Europe/Kyiv")).date() == date(2025, 3, 30)
    with pytest.raises(ValueError, match="timezone-aware"):
        day_bounds(datetime(2025, 3, 30, 12, 0))


def test_month_bounds_handle_leap_year_and_december_rollover() -> None:
    leap_start, leap_end = month_bounds(date(2024, 2, 29), "UTC")
    assert leap_start == datetime(2024, 2, 1, tzinfo=UTC)
    assert leap_end == datetime(2024, 3, 1, tzinfo=UTC)
    december_start, december_end = month_bounds(date(2025, 12, 31), "UTC")
    assert december_start == datetime(2025, 12, 1, tzinfo=UTC)
    assert december_end == datetime(2026, 1, 1, tzinfo=UTC)


@pytest.mark.parametrize(
    ("alias", "canonical"),
    [
        ("monobank", "Монобанк"),
        (" PRIVATBANK ", "ПриватБанк"),
        ("sense", "Сенс Банк"),
        ("o.bank", "Ідея Банк (O.Bank)"),
        ("obank", "Ідея Банк (O.Bank)"),
        ("NOVAPAY", "NovaPay"),
    ],
)
def test_canonical_bank_aliases(alias: str, canonical: str) -> None:
    assert canonical_bank(alias) == canonical


def test_bank_catalog_preserves_names_and_unknown_input() -> None:
    assert "Монобанк" in BANKS
    assert "Ідея Банк (O.Bank)" in BANKS
    assert "NovaPay" in BANKS
    assert canonical_bank("Unknown Bank ") == "Unknown Bank "


@pytest.mark.parametrize(
    ("mode", "expected"),
    [
        ("none", Decimal("0")),
        ("maker", Decimal("0.04")),
        ("taker", Decimal("0.07")),
        ("custom", Decimal("4")),
    ],
)
def test_exchange_fee_modes(mode: str, expected: Decimal) -> None:
    assert (
        exchange_fee_usdt(
            Decimal("40"),
            mode,  # type: ignore[arg-type]
            maker_pct=Decimal("0.1"),
            taker_usdt=Decimal("0.07"),
            custom=Decimal("10"),
            custom_unit="pct",
        )
        == expected
    )


def test_exchange_fee_custom_usdt_and_zero_quantity_taker() -> None:
    assert exchange_fee_usdt(
        Decimal("40"),
        "custom",
        custom=Decimal("0.15"),
        custom_unit="usdt",
    ) == Decimal("0.15")
    assert exchange_fee_usdt(Decimal("0"), "taker", taker_usdt=Decimal("0.07")) == 0


@pytest.mark.parametrize(
    ("price", "expected"),
    [(Decimal("25"), Decimal("40")), (Decimal("0"), Decimal("0")), (Decimal("-1"), Decimal("0"))],
)
def test_quantity_handles_nonpositive_price(price: Decimal, expected: Decimal) -> None:
    assert quantity_usdt(Decimal("1000"), price) == expected


def test_deal_fee_derivation_for_sell_buy_and_transit() -> None:
    sell = calculate_deal_fees(
        uah_amount=Decimal("1000"),
        price=Decimal("25"),
        direction="sell",
        ex_fee_mode="maker",
        maker_pct=Decimal("0.1"),
        allocation_fees=[Decimal("2"), Decimal("3")],
    )
    assert sell.qty_usdt == Decimal("40")
    assert sell.ex_fee_usdt == Decimal("0.04")
    assert sell.bank_fees_uah == Decimal("5")
    assert sell.usdt_net == Decimal("40.04")
    assert sell.uah_net == Decimal("995")
    with money_context():
        expected_real_price = Decimal("995") / Decimal("40.04")
    assert sell.real_price == expected_real_price

    buy = calculate_deal_fees(
        uah_amount=Decimal("1000"),
        price=Decimal("25"),
        direction="buy",
        ex_fee_mode="taker",
        taker_usdt=Decimal("0.07"),
        allocation_fees=[Decimal("5")],
    )
    assert buy.usdt_net == Decimal("39.93")
    assert buy.uah_net == Decimal("1005")

    transit = calculate_deal_fees(
        uah_amount=Decimal("1000"),
        price=Decimal("25"),
        direction="sell",
        ex_fee_mode="none",
        settlement="transit",
        allocation_fees=[Decimal("50")],
    )
    assert transit.bank_fees_uah == 0
    assert transit.real_price == Decimal("25")

    zero_price = calculate_deal_fees(
        uah_amount=Decimal("1000"),
        price=Decimal("0"),
        direction="buy",
        ex_fee_mode="taker",
        taker_usdt=Decimal("0.07"),
    )
    assert zero_price.qty_usdt == zero_price.ex_fee_usdt == zero_price.real_price == 0


@pytest.mark.parametrize(
    ("direction", "mode", "expected"),
    [
        ("sell", "in", True),
        ("buy", "in", False),
        ("buy", "out", True),
        ("sell", "out", False),
        ("buy", "both", True),
        ("sell", "both", True),
    ],
)
def test_direction_counts(direction: str, mode: str, expected: bool) -> None:
    assert direction_counts(direction, mode) is expected  # type: ignore[arg-type]


def test_group_usage_counts_operations_and_fop_forces_inbound_mode() -> None:
    allocations = [
        UsageAllocation("sell", Decimal("100"), "deal-1"),
        UsageAllocation("buy", Decimal("40"), "deal-2"),
        UsageAllocation("sell", Decimal("20"), "deal-3"),
    ]
    inbound = calculate_usage(allocations, "in")
    outbound = calculate_usage(allocations, "out")
    both = calculate_usage(allocations, "both")
    fop_outbound = calculate_usage(allocations, "out", is_fop=True)
    excluded = calculate_usage(allocations, "both", exclude_deal_id="deal-2")
    assert (inbound.turnover, inbound.ops) == (Decimal("120"), 3)
    assert (outbound.turnover, outbound.ops) == (Decimal("40"), 3)
    assert (both.turnover, both.ops) == (Decimal("160"), 3)
    assert (fop_outbound.turnover, fop_outbound.ops) == (Decimal("120"), 3)
    assert (excluded.turnover, excluded.ops) == (Decimal("120"), 2)


@pytest.mark.parametrize(
    ("used", "limit", "expected"),
    [
        (Decimal("0"), Decimal("0"), "none"),
        (Decimal("69.99"), Decimal("100"), "pos"),
        (Decimal("70"), Decimal("100"), "warn"),
        (Decimal("100"), Decimal("100"), "warn"),
        (Decimal("100.01"), Decimal("100"), "neg"),
    ],
)
def test_limit_tone_thresholds(used: Decimal, limit: Decimal, expected: str) -> None:
    assert limit_tone(used, limit, 70) == expected


def test_overall_tone_uses_worst_nonzero_metric() -> None:
    assert overall_tone([]) == "none"
    assert overall_tone(["none", "none"]) == "none"
    assert overall_tone(["none", "pos"]) == "pos"
    assert overall_tone(["pos", "warn"]) == "warn"
    assert overall_tone(["warn", "neg"]) == "neg"


def test_stats_closed_volume_and_fee_formulas() -> None:
    result = compute_stats(
        [
            DealStat("sell", Decimal("1000"), Decimal("50"), Decimal("1"), Decimal("10")),
            DealStat("buy", Decimal("1100"), Decimal("55"), Decimal("2"), Decimal("20")),
        ],
        warm_uah=Decimal("0"),
        usdt_rate=Decimal("41.65"),
    )

    assert result.sell.qty_usdt == Decimal("20")
    assert result.buy.qty_usdt == Decimal("20")
    assert result.avg_sell == Decimal("50")
    assert result.avg_buy == Decimal("55")
    assert result.spread == Decimal("-5")
    assert result.matched_usdt == Decimal("20")
    assert result.unclosed_usdt == 0
    assert result.gross_usdt.quantize(Decimal("0.000001")) == Decimal("-1.818182")
    assert result.exchange_fees_usdt == Decimal("3")
    assert result.bank_fees_usdt.quantize(Decimal("0.000001")) == Decimal("0.545455")
    assert result.net_usdt is not None
    assert result.net_usdt.quantize(Decimal("0.000001")) == Decimal("-5.363636")
    assert result.net_uah == result.net_usdt * result.conversion_rate
    assert result.turnover_uah == Decimal("2100")
    assert result.turnover_usdt == Decimal("40")
    assert result.total_fees_uah == Decimal("195")


def test_stats_unclosed_empty_and_warmup_only_cases() -> None:
    unclosed = compute_stats(
        [DealStat("sell", Decimal("1000"), Decimal("40"))],
        warm_uah=Decimal("0"),
        usdt_rate=Decimal("41.65"),
    )
    assert unclosed.matched_usdt == 0
    assert unclosed.unclosed_usdt == Decimal("25")
    assert unclosed.net_usdt is None

    empty = compute_stats([], warm_uah=Decimal("0"), usdt_rate=Decimal("0"))
    assert empty.conversion_rate == Decimal("1")
    assert empty.net_usdt is None

    warm_only = compute_stats([], warm_uah=Decimal("8"), usdt_rate=Decimal("40"))
    assert warm_only.matched_usdt == 0
    assert warm_only.warm_usdt == Decimal("0.2")
    assert warm_only.net_usdt == Decimal("-0.2")
    assert warm_only.net_uah == Decimal("-8")


def test_domain_modules_import_only_pure_dependencies() -> None:
    domain_dir = Path(__file__).parents[2] / "app" / "domain"
    allowed_roots = {
        "app",
        "collections",
        "contextlib",
        "dataclasses",
        "datetime",
        "decimal",
        "types",
        "typing",
        "zoneinfo",
    }
    for module_path in domain_dir.glob("*.py"):
        tree = ast.parse(module_path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module is not None:
                imported = [node.module]
            else:
                continue
            for module in imported:
                root = module.split(".", maxsplit=1)[0]
                assert root in allowed_roots, f"{module_path.name} imports {module}"
                if root == "app":
                    assert module.startswith("app.domain."), f"{module_path.name} imports {module}"
