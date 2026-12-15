"""One delivery task per allocation, with append-only state events."""

from datetime import datetime
from uuid import UUID

from geoalchemy2 import Geography
from geoalchemy2.elements import WKBElement
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.models import BaseModelMixin
from app.extensions import db

DELIVERY_STATUSES = (
    "ASSIGNED",
    "PICKED_UP",
    "IN_TRANSIT",
    "DELIVERED",
    "CONFIRMED",
    "CANCELLED",
    "FAILED",
)
ACTIVE_DELIVERY_STATUSES = DELIVERY_STATUSES[:4]


class DeliveryTask(BaseModelMixin, db.Model):
    __tablename__ = "delivery_tasks"
    __table_args__ = (
        CheckConstraint(
            "status IN ('ASSIGNED', 'PICKED_UP', 'IN_TRANSIT', 'DELIVERED', 'CONFIRMED', 'CANCELLED', 'FAILED')",
            name="valid_delivery_status",
        ),
        Index("ix_delivery_volunteer_status", "volunteer_id", "status"),
    )

    allocation_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("allocations.id"), unique=True, nullable=False
    )
    volunteer_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("volunteer_profiles.id"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="ASSIGNED")
    assigned_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    picked_up_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    events: Mapped[list["DeliveryEvent"]] = relationship(
        back_populates="task", cascade="all, delete-orphan"
    )


class DeliveryEvent(BaseModelMixin, db.Model):
    __tablename__ = "delivery_events"
    __table_args__ = (
        CheckConstraint(
            "status IN ('ASSIGNED', 'PICKED_UP', 'IN_TRANSIT', 'DELIVERED', 'CONFIRMED', 'CANCELLED', 'FAILED')",
            name="valid_delivery_event_status",
        ),
    )

    delivery_task_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("delivery_tasks.id"), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    location: Mapped[WKBElement | None] = mapped_column(
        Geography(geometry_type="POINT", srid=4326, spatial_index=True)
    )
    remarks: Mapped[str | None] = mapped_column(Text)
    task: Mapped[DeliveryTask] = relationship(back_populates="events")
