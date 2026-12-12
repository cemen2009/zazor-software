from decimal import Decimal, InvalidOperation
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, PlainSerializer


def to_camel(value: str) -> str:
    first, *rest = value.split("_")
    return first + "".join(part.capitalize() for part in rest)


def parse_decimal_string(value: object) -> Decimal:
    if isinstance(value, Decimal):
        return value
    if not isinstance(value, str):
        raise ValueError("Money and rate values must be decimal strings")
    try:
        return Decimal(value)
    except InvalidOperation as exc:
        raise ValueError("Value must be a valid decimal string") from exc


def format_decimal(value: Decimal) -> str:
    """Plain (never scientific) notation, e.g. ``0E-10`` -> ``0.0000000000``."""
    return format(value, "f")


_AS_STRING = PlainSerializer(format_decimal, return_type=str, when_used="json")

# Request money/rates: JSON strings only. Responses: always serialized as plain strings.
DecimalString = Annotated[Decimal, BeforeValidator(parse_decimal_string), _AS_STRING]
DecimalOut = Annotated[Decimal, _AS_STRING]


class CamelModel(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        from_attributes=True,
        extra="forbid",
    )


class SettingsUpdate(CamelModel):
    usdt_rate: DecimalString = Field(gt=0)
    start_capital: DecimalString = Field(ge=0)
    turnover_mode: Literal["in", "out", "both"]
    maker_pct: DecimalString = Field(ge=0)
    taker_usdt: DecimalString = Field(ge=0)
    platforms: list[str] = Field(min_length=1)
    theme: Literal["light", "dark"]


class SettingsResponse(SettingsUpdate):
    pass
