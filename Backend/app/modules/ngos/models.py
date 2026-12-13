"""NGO profile model."""

from uuid import UUID

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    ForeignKey,
    Integer,
    String,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import BaseModelMixin
from app.extensions import db


class NGOProfile(BaseModelMixin, db.Model):
    """NGO information and food distribution capacity."""

    __tablename__ = "ngo_profiles"

    __table_args__ = (
        CheckConstraint(
            "daily_capacity_meals >= 0",
            name="valid_daily_capacity",
        ),
        CheckConstraint(
            "current_beneficiaries >= 0",
            name="valid_beneficiary_count",
        ),
    )

    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id"),
        unique=True,
        nullable=False,
    )

    organization_name: Mapped[str] = mapped_column(
        String(150),
        nullable=False,
    )

    registration_number: Mapped[str | None] = mapped_column(
        String(100),
        unique=True,
        nullable=True,
    )

    ngo_type: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
    )

    beneficiary_group: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
    )

    daily_capacity_meals: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
    )

    current_beneficiaries: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
    )

    accepted_food_categories: Mapped[list[str]] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"),
        nullable=False,
        default=list,
    )

    address_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("addresses.id"),
        nullable=True,
    )

    is_verified: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
    )

    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
    )
