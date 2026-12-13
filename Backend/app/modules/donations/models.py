"""Database models for surplus food donations."""

from datetime import datetime
from decimal import Decimal
from enum import Enum
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.models import BaseModelMixin
from app.extensions import db


class DonationStatus(str, Enum):
    """Supported donation lifecycle statuses."""

    CREATED = "CREATED"
    PRIORITIZED = "PRIORITIZED"
    MATCHED = "MATCHED"
    ALLOCATED = "ALLOCATED"
    ACCEPTED = "ACCEPTED"
    VOLUNTEER_ASSIGNED = "VOLUNTEER_ASSIGNED"
    PICKED_UP = "PICKED_UP"
    IN_TRANSIT = "IN_TRANSIT"
    DELIVERED = "DELIVERED"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"
    EXPIRED = "EXPIRED"
    REJECTED = "REJECTED"
    FAILED = "FAILED"


class Donation(BaseModelMixin, db.Model):
    """Parent record for a surplus food donation."""

    __tablename__ = "donations"

    __table_args__ = (
        CheckConstraint(
            "status IN ("
            "'CREATED', 'PRIORITIZED', 'MATCHED', "
            "'ALLOCATED', 'ACCEPTED', "
            "'VOLUNTEER_ASSIGNED', 'PICKED_UP', "
            "'IN_TRANSIT', 'DELIVERED', 'COMPLETED', "
            "'CANCELLED', 'EXPIRED', 'REJECTED', 'FAILED'"
            ")",
            name="valid_donation_status",
        ),
        Index(
            "ix_donations_donor_status",
            "donor_id",
            "status",
        ),
        Index(
            "ix_donations_status_pickup_deadline",
            "status",
            "pickup_deadline",
        ),
    )

    donor_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("donor_profiles.id"),
        nullable=False,
    )

    pickup_address_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("addresses.id"),
        nullable=False,
    )

    status: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default=DonationStatus.CREATED.value,
    )

    pickup_deadline: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )

    notes: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    items: Mapped[list["DonationItem"]] = relationship(
        back_populates="donation",
        cascade="all, delete-orphan",
    )


class DonationItem(BaseModelMixin, db.Model):
    """Individual food item within a donation."""

    __tablename__ = "donation_items"

    __table_args__ = (
        CheckConstraint(
            "quantity_kg > 0",
            name="valid_food_quantity",
        ),
        CheckConstraint(
            "meal_count > 0",
            name="valid_meal_count",
        ),
        CheckConstraint(
            "usable_until > prepared_at",
            name="valid_food_expiry",
        ),
        CheckConstraint(
            "food_type IN ("
            "'bread_bakery', 'cooked_meal', "
            "'dairy_based', 'fruits', 'mixed_meal', "
            "'packaged_food', 'rice_based', 'vegetables'"
            ")",
            name="valid_food_type",
        ),
        CheckConstraint(
            "food_category IN ("
            "'bakery', 'fruit', 'non_vegetarian', "
            "'packaged', 'vegan', 'vegetarian'"
            ")",
            name="valid_food_category",
        ),
        CheckConstraint(
            "storage_condition IN ('ambient', 'frozen', 'insulated', 'refrigerated')",
            name="valid_storage_condition",
        ),
        CheckConstraint(
            "packaging_type IN ("
            "'covered_container', 'open_container', "
            "'sealed', 'vacuum_packed'"
            ")",
            name="valid_packaging_type",
        ),
    )

    donation_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "donations.id",
            ondelete="CASCADE",
        ),
        nullable=False,
        index=True,
    )

    food_type: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
    )

    food_category: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
    )

    quantity_kg: Mapped[Decimal] = mapped_column(
        Numeric(10, 2),
        nullable=False,
    )

    meal_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    prepared_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )

    usable_until: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )

    storage_condition: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
    )

    packaging_type: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
    )

    donation: Mapped["Donation"] = relationship(
        back_populates="items",
    )
