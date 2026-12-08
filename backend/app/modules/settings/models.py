from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Numeric, Text, func, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class UserSettings(Base):
    __tablename__ = "user_settings"
    __table_args__ = (
        CheckConstraint("turnover_mode IN ('in', 'out', 'both')", name="turnover_mode"),
    )

    owner_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
    )
    usdt_rate: Mapped[Decimal] = mapped_column(
        Numeric(18, 6), server_default=text("41.65"), nullable=False
    )
    start_capital: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), server_default=text("0"), nullable=False
    )
    turnover_mode: Mapped[str] = mapped_column(
        Text,
        server_default=text("'out'"),
        nullable=False,
    )
    maker_pct: Mapped[Decimal] = mapped_column(
        Numeric(8, 4), server_default=text("0.08"), nullable=False
    )
    taker_usdt: Mapped[Decimal] = mapped_column(
        Numeric(18, 8), server_default=text("0.07"), nullable=False
    )
    platforms: Mapped[list[str]] = mapped_column(
        ARRAY(Text),
        server_default=text("ARRAY['Binance','Bybit','OKX']::text[]"),
        nullable=False,
    )
    theme: Mapped[str] = mapped_column(Text, server_default=text("'light'"), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
