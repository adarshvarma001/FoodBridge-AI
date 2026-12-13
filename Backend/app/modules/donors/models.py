"""Donor profile model."""

from uuid import UUID

from sqlalchemy import Boolean, ForeignKey, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import BaseModelMixin
from app.extensions import db


class DonorProfile(BaseModelMixin, db.Model):
    """Individual or organizational food donor."""

    __tablename__ = "donor_profiles"

    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id"),
        unique=True,
        nullable=False,
    )

    donor_type: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
    )

    organization_name: Mapped[str | None] = mapped_column(
        String(150),
        nullable=True,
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
