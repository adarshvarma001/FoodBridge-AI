"""Volunteer profile model."""

from decimal import Decimal
from uuid import UUID

from geoalchemy2 import Geography
from geoalchemy2.elements import WKBElement
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    Numeric,
    String,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, query_expression

from app.core.models import BaseModelMixin
from app.extensions import db


class VolunteerProfile(BaseModelMixin, db.Model):
    """Volunteer availability and delivery capabilities."""

    __tablename__ = "volunteer_profiles"
    has_active_delivery: Mapped[bool] = query_expression()

    __table_args__ = (
        CheckConstraint(
            "vehicle_capacity_kg >= 0",
            name="valid_vehicle_capacity",
        ),
    )

    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id"),
        unique=True,
        nullable=False,
    )

    vehicle_type: Mapped[str | None] = mapped_column(
        String(30),
        nullable=True,
    )

    vehicle_capacity_kg: Mapped[Decimal] = mapped_column(
        Numeric(10, 2),
        nullable=False,
        default=0,
    )

    current_location: Mapped[WKBElement | None] = mapped_column(
        Geography(
            geometry_type="POINT",
            srid=4326,
            spatial_index=True,
        ),
        nullable=True,
    )

    is_available: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
    )

    is_verified: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
    )
