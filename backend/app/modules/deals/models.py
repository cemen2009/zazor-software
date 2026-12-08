from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


class Deal(Base, TimestampMixin):
    __tablename__ = "deals"
    __table_args__ = (
        CheckConstraint("direction IN ('sell', 'buy')", name="direction"),
        CheckConstraint("uah_amount > 0", name="uah_amount_positive"),
        CheckConstraint("price > 0", name="price_positive"),
        CheckConstraint("ex_fee_mode IN ('none', 'maker', 'taker', 'custom')", name="ex_fee_mode"),
        CheckConstraint("ex_fee_custom_unit IN ('pct', 'usdt')", name="ex_fee_custom_unit"),
        CheckConstraint("settlement IN ('cards', 'transit')", name="settlement"),
        CheckConstraint("status IN ('active', 'void')", name="status"),
        Index(
            "uq_deals_owner_idempotency_key",
            "owner_id",
            "idempotency_key",
            unique=True,
            postgresql_where=text("idempotency_key IS NOT NULL"),
        ),
        Index(
            "ix_deals_owner_ts_active",
            "owner_id",
            text("ts DESC"),
            postgresql_where=text("status = 'active'"),
        ),
        Index("ix_deals_owner_posted_at", "owner_id", "posted_at"),
    )

    id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )
    owner_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    platform: Mapped[str] = mapped_column(Text, nullable=False)
    direction: Mapped[str] = mapped_column(Text, nullable=False)
    uah_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    price: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    ex_fee_mode: Mapped[str] = mapped_column(Text, nullable=False)
    ex_fee_custom: Mapped[Decimal] = mapped_column(
        Numeric(18, 8), server_default=text("0"), nullable=False
    )
    ex_fee_custom_unit: Mapped[str] = mapped_column(
        Text, server_default=text("'pct'"), nullable=False
    )
    ex_fee_usdt: Mapped[Decimal] = mapped_column(
        Numeric(28, 10), server_default=text("0"), nullable=False
    )
    settlement: Mapped[str] = mapped_column(Text, nullable=False)
    counterparty: Mapped[str | None] = mapped_column(Text)
    memo: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, server_default=text("'active'"), nullable=False)
    voided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    posted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()"), nullable=False
    )
    idempotency_key: Mapped[str | None] = mapped_column(Text)
    version: Mapped[int] = mapped_column(Integer, server_default=text("1"), nullable=False)


class DealAllocation(Base):
    __tablename__ = "deal_allocations"
    __table_args__ = (
        CheckConstraint("amount > 0", name="amount_positive"),
        CheckConstraint("fee >= 0", name="fee_nonnegative"),
        Index("ix_deal_allocations_card_id", "card_id"),
        Index("ix_deal_allocations_deal_id", "deal_id"),
    )

    id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )
    deal_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("deals.id", ondelete="CASCADE"),
        nullable=False,
    )
    owner_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    card_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("cards.id", ondelete="RESTRICT"),
        nullable=False,
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    fee: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
