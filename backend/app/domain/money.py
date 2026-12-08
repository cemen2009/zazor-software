from collections.abc import Iterator
from contextlib import contextmanager
from decimal import ROUND_HALF_UP, Context, Decimal, localcontext

UAH_QUANTUM = Decimal("0.01")
PRICE_QUANTUM = Decimal("0.000001")
USDT_QUANTUM = Decimal("0.0000000001")
RATE_QUANTUM = Decimal("0.000001")
DECIMAL_CONTEXT = Context(prec=38, rounding=ROUND_HALF_UP)


def to_decimal(value: Decimal | int | str) -> Decimal:
    if isinstance(value, Decimal):
        return value
    return Decimal(value)


@contextmanager
def money_context() -> Iterator[Context]:
    with localcontext(DECIMAL_CONTEXT) as context:
        yield context


def quantize(value: Decimal, quantum: Decimal) -> Decimal:
    with money_context():
        return value.quantize(quantum, rounding=ROUND_HALF_UP)


def quantize_uah(value: Decimal) -> Decimal:
    return quantize(value, UAH_QUANTUM)


def quantize_price(value: Decimal) -> Decimal:
    return quantize(value, PRICE_QUANTUM)


def quantize_usdt(value: Decimal) -> Decimal:
    return quantize(value, USDT_QUANTUM)


def quantize_rate(value: Decimal) -> Decimal:
    return quantize(value, RATE_QUANTUM)
