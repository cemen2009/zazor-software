from decimal import Decimal, InvalidOperation
from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, field_serializer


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


DecimalString = Annotated[Decimal, BeforeValidator(parse_decimal_string)]


class CamelModel(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        from_attributes=True,
        extra="forbid",
    )

    @field_serializer("*", when_used="json")
    def serialize_decimal_strings(self, value: Any) -> Any:
        if isinstance(value, Decimal):
            return format(value, "f")
        return value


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
