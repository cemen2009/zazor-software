from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    CHAR,
    Boolean,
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


class LimitGroup(Base, TimestampMixin):
    __tablename__ = "limit_groups"
    __table_args__ = (
        CheckConstraint("kind IN ('bank', 'fop')", name="kind"),
        Index(
            "uq_limit_groups_owner_bank",
            "owner_id",
            "bank",
            unique=True,
            postgresql_where=text("kind = 'bank'"),
        ),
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
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    bank: Mapped[str] = mapped_column(Text, nullable=False)
    daily_limit: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    monthly_limit: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    daily_ops: Mapped[int] = mapped_column(Integer, nullable=False)
    monthly_ops: Mapped[int] = mapped_column(Integer, nullable=False)
    warn_pct: Mapped[int] = mapped_column(Integer, server_default=text("70"), nullable=False)
    version: Mapped[int] = mapped_column(Integer, server_default=text("1"), nullable=False)


class Card(Base, TimestampMixin):
    __tablename__ = "cards"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'paused', 'blocked', 'archived')", name="status"),
        Index(
            "uq_cards_one_fop_per_limit_group",
            "limit_group_id",
            unique=True,
            postgresql_where=text("is_fop"),
        ),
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
    limit_group_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("limit_groups.id", ondelete="RESTRICT"),
        nullable=False,
    )
    bank: Mapped[str] = mapped_column(Text, nullable=False)
    nickname: Mapped[str | None] = mapped_column(Text)
    last4: Mapped[str] = mapped_column(CHAR(4), nullable=False)
    is_fop: Mapped[bool] = mapped_column(Boolean, server_default=text("false"), nullable=False)
    status: Mapped[str] = mapped_column(Text, server_default=text("'active'"), nullable=False)
    block_reason: Mapped[str | None] = mapped_column(Text)
    frozen_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), server_default=text("0"), nullable=False
    )
    frozen_reason: Mapped[str | None] = mapped_column(Text)
    max_single: Mapped[Decimal | None] = mapped_column(Numeric(18, 2))
    default_fee_pct: Mapped[Decimal] = mapped_column(
        Numeric(8, 4), server_default=text("0.08"), nullable=False
    )
    default_fee_fixed: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), server_default=text("0"), nullable=False
    )
    notes: Mapped[str | None] = mapped_column(Text)
    version: Mapped[int] = mapped_column(Integer, server_default=text("1"), nullable=False)


class BalanceCheckpoint(Base):
    __tablename__ = "balance_checkpoints"
    __table_args__ = (
        CheckConstraint("subject_type IN ('card', 'exchange')", name="subject_type"),
        CheckConstraint(
            "(subject_type = 'card' AND card_id IS NOT NULL AND platform IS NULL) OR "
            "(subject_type = 'exchange' AND card_id IS NULL AND platform IS NOT NULL)",
            name="subject_reference",
        ),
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
    subject_type: Mapped[str] = mapped_column(Text, nullable=False)
    card_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("cards.id", ondelete="CASCADE"),
    )
    platform: Mapped[str | None] = mapped_column(Text)
    amount: Mapped[Decimal] = mapped_column(Numeric(28, 10), nullable=False)
    as_of: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("now()"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("now()"),
        nullable=False,
    )
