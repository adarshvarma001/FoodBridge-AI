"""Database models for FoodBridge AI food allocations."""

from datetime import datetime
from decimal import Decimal
from enum import Enum
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.models import BaseModelMixin
from app.extensions import db


class AllocationStatus(str, Enum):
    """Supported allocation lifecycle statuses."""

    PENDING = "PENDING"
    ACCEPTED = "ACCEPTED"
    REJECTED = "REJECTED"
    CANCELLED = "CANCELLED"
    EXPIRED = "EXPIRED"
    IN_DELIVERY = "IN_DELIVERY"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class Allocation(BaseModelMixin, db.Model):
    """Allocation of surplus food from a donation to an NGO."""

    __tablename__ = "allocations"

    __table_args__ = (
        CheckConstraint(
            "status IN ("
            "'PENDING', 'ACCEPTED', 'REJECTED', "
            "'CANCELLED', 'EXPIRED', 'IN_DELIVERY', "
            "'COMPLETED', 'FAILED'"
            ")",
            name="valid_allocation_status",
        ),
        CheckConstraint(
            "distance_km >= 0 AND distance_km <= 20100",
            name="valid_allocation_distance",
        ),
        CheckConstraint(
            "matching_score >= 0 AND matching_score <= 1",
            name="valid_matching_score",
        ),
        CheckConstraint(
            "("
            "status IN ('ACCEPTED', 'IN_DELIVERY', 'COMPLETED') "
            "AND accepted_at IS NOT NULL"
            ") OR ("
            "status IN ('PENDING', 'REJECTED') "
            "AND accepted_at IS NULL"
            ") OR ("
            "status IN ('CANCELLED', 'EXPIRED', 'FAILED')"
            ")",
            name="consistent_allocation_acceptance",
        ),
        Index(
            "ix_allocations_donation_status",
            "donation_id",
            "status",
        ),
        Index(
            "ix_allocations_ngo_status",
            "ngo_id",
            "status",
        ),
    )

    donation_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("donations.id"),
        nullable=False,
    )

    ngo_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("ngo_profiles.id"),
        nullable=False,
    )

    distance_km: Mapped[float] = mapped_column(
        Float,
        nullable=False,
    )

    matching_score: Mapped[float] = mapped_column(
        Float,
        nullable=False,
    )

    status: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default=AllocationStatus.PENDING.value,
    )

    accepted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    items: Mapped[list["AllocationItem"]] = relationship(
        back_populates="allocation",
        cascade="all, delete-orphan",
    )


class AllocationItem(BaseModelMixin, db.Model):
    """Individual donation item quantity allocated to an NGO."""

    __tablename__ = "allocation_items"

    __table_args__ = (
        UniqueConstraint(
            "allocation_id",
            "donation_item_id",
            name="uq_allocation_items_allocation_donation_item",
        ),
        CheckConstraint(
            "allocated_meals > 0",
            name="valid_allocated_meals",
        ),
        CheckConstraint(
            "allocated_quantity_kg > 0 AND allocated_quantity_kg <= 99999999.99",
            name="valid_allocated_quantity",
        ),
    )

    allocation_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "allocations.id",
            ondelete="CASCADE",
        ),
        nullable=False,
    )

    donation_item_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("donation_items.id"),
        nullable=False,
        index=True,
    )

    allocated_meals: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    allocated_quantity_kg: Mapped[Decimal] = mapped_column(
        Numeric(10, 2),
        nullable=False,
    )

    allocation: Mapped["Allocation"] = relationship(
        back_populates="items",
    )
