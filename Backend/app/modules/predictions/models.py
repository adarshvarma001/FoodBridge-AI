"""Database models for FoodBridge AI predictions."""

from datetime import UTC, date, datetime
from enum import Enum
from uuid import UUID

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import BaseModelMixin
from app.extensions import db


class UrgencyLevel(str, Enum):
    """Supported donation urgency levels."""

    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


class EligibilityStatus(str, Enum):
    """Supported preliminary eligibility statuses."""

    ELIGIBLE = "ELIGIBLE"
    REVIEW = "REVIEW"
    REJECTED = "REJECTED"


class UrgencyPrediction(BaseModelMixin, db.Model):
    """Historical urgency prediction for a donation item."""

    __tablename__ = "urgency_predictions"

    __table_args__ = (
        CheckConstraint(
            "urgency_level IN ('HIGH', 'MEDIUM', 'LOW')",
            name="valid_urgency_level",
        ),
        CheckConstraint(
            "eligibility_status IN ('ELIGIBLE', 'REVIEW', 'REJECTED')",
            name="valid_eligibility_status",
        ),
        CheckConstraint(
            "confidence >= 0 AND confidence <= 1",
            name="valid_confidence",
        ),
        CheckConstraint(
            "("
            "eligibility_status = 'ELIGIBLE' "
            "AND urgency_level IS NOT NULL "
            "AND confidence IS NOT NULL "
            "AND probabilities IS NOT NULL"
            ") OR ("
            "eligibility_status IN ('REVIEW', 'REJECTED') "
            "AND urgency_level IS NULL "
            "AND confidence IS NULL "
            "AND probabilities IS NULL"
            ")",
            name="consistent_prediction_result",
        ),
        Index(
            "ix_urgency_predictions_item_predicted_at",
            "donation_item_id",
            "predicted_at",
        ),
    )

    donation_item_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "donation_items.id",
            ondelete="CASCADE",
        ),
        nullable=False,
    )

    urgency_level: Mapped[str | None] = mapped_column(
        String(10),
        nullable=True,
    )

    eligibility_status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
    )

    confidence: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    probabilities: Mapped[dict | None] = mapped_column(
        JSON(none_as_null=True).with_variant(
            JSONB(none_as_null=True),
            "postgresql",
        ),
        nullable=True,
    )

    input_features: Mapped[dict] = mapped_column(
        JSON(none_as_null=True).with_variant(
            JSONB(none_as_null=True),
            "postgresql",
        ),
        nullable=False,
    )

    model_version: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    predicted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
    )


class DemandPrediction(BaseModelMixin, db.Model):
    """Historical next-day NGO demand forecast."""

    __tablename__ = "demand_predictions"

    __table_args__ = (
        CheckConstraint(
            "predicted_meal_demand >= 0",
            name="valid_predicted_demand",
        ),
        Index(
            "ix_demand_predictions_ngo_forecast_date",
            "ngo_id",
            "forecast_date",
        ),
        Index(
            "ix_demand_predictions_ngo_predicted_at",
            "ngo_id",
            "predicted_at",
        ),
    )

    ngo_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("ngo_profiles.id"),
        nullable=False,
    )

    forecast_date: Mapped[date] = mapped_column(
        Date,
        nullable=False,
    )

    predicted_meal_demand: Mapped[float] = mapped_column(
        Float,
        nullable=False,
    )

    input_features: Mapped[dict] = mapped_column(
        JSON(none_as_null=True).with_variant(
            JSONB(none_as_null=True),
            "postgresql",
        ),
        nullable=False,
    )

    model_version: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    predicted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
    )


class NGODailyDemand(BaseModelMixin, db.Model):
    """Daily historical meal demand for an NGO."""

    __tablename__ = "ngo_daily_demand"

    __table_args__ = (
        UniqueConstraint(
            "ngo_id",
            "demand_date",
            name="uq_ngo_daily_demand_ngo_date",
        ),
        CheckConstraint(
            "actual_meal_demand >= 0",
            name="valid_actual_meal_demand",
        ),
        CheckConstraint(
            "planned_beneficiaries >= 0",
            name="valid_planned_beneficiaries",
        ),
        CheckConstraint(
            "daily_capacity_meals >= 0",
            name="valid_daily_capacity",
        ),
    )

    ngo_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("ngo_profiles.id"),
        nullable=False,
    )

    demand_date: Mapped[date] = mapped_column(
        Date,
        nullable=False,
    )

    actual_meal_demand: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    planned_beneficiaries: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    daily_capacity_meals: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    is_holiday: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
    )
