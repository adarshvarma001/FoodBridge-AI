"""Database models for NGO food inventory."""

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
    String,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import BaseModelMixin
from app.extensions import db


class NGOInventory(BaseModelMixin, db.Model):
    """Individual batch of food available at an NGO."""

    __tablename__ = "ngo_inventory"

    __table_args__ = (
        CheckConstraint(
            "food_category IN ("
            "'bakery', 'fruit', 'non_vegetarian', "
            "'packaged', 'vegan', 'vegetarian'"
            ")",
            name="valid_food_category",
        ),
        CheckConstraint(
            "available_meals >= 0",
            name="valid_available_meals",
        ),
        CheckConstraint(
            "quantity_kg >= 0 AND quantity_kg <= 99999999.99",
            name="valid_inventory_quantity",
        ),
        CheckConstraint(
            "("
            "available_meals = 0 AND quantity_kg = 0"
            ") OR ("
            "available_meals > 0 AND quantity_kg > 0"
            ")",
            name="consistent_inventory_quantity",
        ),
        Index(
            "ix_ngo_inventory_ngo_expires_at",
            "ngo_id",
            "expires_at",
        ),
        Index(
            "ix_ngo_inventory_ngo_food_category",
            "ngo_id",
            "food_category",
        ),
    )

    ngo_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("ngo_profiles.id"),
        nullable=False,
    )

    food_category: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
    )

    available_meals: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
    )

    quantity_kg: Mapped[Decimal] = mapped_column(
        Numeric(10, 2),
        nullable=False,
        default=Decimal("0.00"),
    )

    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
