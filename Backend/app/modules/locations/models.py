"""City and address models."""

from uuid import UUID

from geoalchemy2 import Geography
from geoalchemy2.elements import WKBElement
from sqlalchemy import (
    ForeignKey,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import BaseModelMixin
from app.extensions import db


class City(BaseModelMixin, db.Model):
    """Supported city master data."""

    __tablename__ = "cities"

    __table_args__ = (
        UniqueConstraint(
            "name",
            "state",
            "country",
        ),
    )

    name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    state: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    country: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        default="India",
    )

    location: Mapped[WKBElement | None] = mapped_column(
        Geography(
            geometry_type="POINT",
            srid=4326,
            spatial_index=True,
        ),
        nullable=True,
    )


class Address(BaseModelMixin, db.Model):
    """Physical address with geographic coordinates."""

    __tablename__ = "addresses"

    city_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("cities.id"),
        nullable=False,
    )

    address_line: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    postal_code: Mapped[str | None] = mapped_column(
        String(10),
        nullable=True,
    )

    location: Mapped[WKBElement] = mapped_column(
        Geography(
            geometry_type="POINT",
            srid=4326,
            spatial_index=True,
        ),
        nullable=False,
    )
