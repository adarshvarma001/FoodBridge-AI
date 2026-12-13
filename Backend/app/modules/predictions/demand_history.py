"""NGO daily demand history and automatic forecasting."""

from datetime import date, datetime, timedelta
from uuid import UUID

from sqlalchemy import select

from app.core.exceptions import (
    ConflictError,
    NotFoundError,
    ValidationError,
)
from app.extensions import db
from app.ml.features import IST
from app.models import NGODailyDemand
from app.modules.predictions.demand import (
    get_forecast_ngo,
    predict_ngo_demand,
)

HISTORY_WINDOW_DAYS = 30
MAX_INTEGER = 2_147_483_647

DAILY_DEMAND_FIELDS = (
    "actual_meal_demand",
    "planned_beneficiaries",
    "daily_capacity_meals",
    "is_holiday",
)


def get_local_date() -> date:
    """Return the current Indian calendar date."""

    return datetime.now(IST).date()


def validate_calendar_date(value: date) -> None:
    """Require a calendar date rather than a timestamp."""

    if type(value) is not date:
        raise ValidationError("A valid calendar date is required.")


def serialize_daily_demand(
    record: NGODailyDemand,
) -> dict:
    """Serialize a daily demand record."""

    return {
        "id": str(record.id),
        "ngo_id": str(record.ngo_id),
        "demand_date": record.demand_date.isoformat(),
        "actual_meal_demand": record.actual_meal_demand,
        "planned_beneficiaries": record.planned_beneficiaries,
        "daily_capacity_meals": record.daily_capacity_meals,
        "is_holiday": record.is_holiday,
        "created_at": record.created_at.isoformat(),
        "updated_at": record.updated_at.isoformat(),
    }


def validate_daily_demand(
    demand_date: date,
    data: dict,
) -> dict:
    """Validate a complete historical demand record."""

    validate_calendar_date(demand_date)

    if demand_date >= get_local_date():
        raise ValidationError(
            "Actual demand can only be recorded for completed calendar days."
        )

    if not isinstance(data, dict):
        raise ValidationError("Daily demand data must be a dictionary.")

    expected = set(DAILY_DEMAND_FIELDS)
    received = set(data)

    if expected != received:
        raise ValidationError(
            "Invalid daily demand fields.",
            details={
                "missing": sorted(expected - received),
                "unexpected": sorted(received - expected),
            },
        )

    validated = {}

    for field in (
        "actual_meal_demand",
        "planned_beneficiaries",
        "daily_capacity_meals",
    ):
        value = data[field]

        if type(value) is not int or value < 0 or value > MAX_INTEGER:
            raise ValidationError(
                f"{field} must be a non-negative integer not exceeding {MAX_INTEGER}."
            )

        validated[field] = value

    if type(data["is_holiday"]) is not bool:
        raise ValidationError("is_holiday must be a boolean.")

    validated["is_holiday"] = data["is_holiday"]

    return validated


def find_daily_demand(
    ngo_id: UUID,
    demand_date: date,
) -> NGODailyDemand | None:
    """Find an existing daily demand record."""

    return db.session.scalar(
        select(NGODailyDemand)
        .where(
            NGODailyDemand.ngo_id == ngo_id,
            NGODailyDemand.demand_date == demand_date,
        )
        .execution_options(populate_existing=True)
    )


def create_daily_demand(
    ngo_id: UUID,
    demand_date: date,
    data: dict,
) -> dict:
    """Create a historical demand record."""

    try:
        get_forecast_ngo(
            ngo_id,
            for_update=True,
        )

        validated = validate_daily_demand(
            demand_date,
            data,
        )

        existing = find_daily_demand(
            ngo_id,
            demand_date,
        )

        if existing is not None:
            raise ConflictError("Daily demand already exists for this date.")

        record = NGODailyDemand(
            ngo_id=ngo_id,
            demand_date=demand_date,
            **validated,
        )

        db.session.add(record)
        db.session.flush()

        response = serialize_daily_demand(record)

        db.session.commit()

        return response

    except Exception:
        db.session.rollback()
        raise


def update_daily_demand(
    ngo_id: UUID,
    demand_date: date,
    data: dict,
) -> dict:
    """Correct an existing historical demand record."""

    try:
        get_forecast_ngo(
            ngo_id,
            for_update=True,
        )

        validate_calendar_date(demand_date)

        if not isinstance(data, dict) or not data:
            raise ValidationError("At least one update field is required.")

        unexpected = set(data) - set(DAILY_DEMAND_FIELDS)

        if unexpected:
            raise ValidationError(
                "Unexpected daily demand fields.",
                details={
                    "unexpected": sorted(unexpected),
                },
            )

        record = find_daily_demand(
            ngo_id,
            demand_date,
        )

        if record is None:
            raise NotFoundError("Daily demand record not found.")

        merged = {field: getattr(record, field) for field in DAILY_DEMAND_FIELDS}

        merged.update(data)

        validated = validate_daily_demand(
            demand_date,
            merged,
        )

        for field, value in validated.items():
            setattr(record, field, value)

        db.session.flush()
        db.session.refresh(record)

        response = serialize_daily_demand(record)

        db.session.commit()

        return response

    except Exception:
        db.session.rollback()
        raise


def get_daily_demand(
    ngo_id: UUID,
    demand_date: date,
) -> dict:
    """Retrieve daily demand for a particular date."""

    get_forecast_ngo(ngo_id)

    validate_calendar_date(demand_date)

    record = find_daily_demand(
        ngo_id,
        demand_date,
    )

    if record is None:
        raise NotFoundError("Daily demand record not found.")

    return serialize_daily_demand(record)


def list_daily_demand(
    ngo_id: UUID,
    *,
    start_date: date | None = None,
    end_date: date | None = None,
) -> list[dict]:
    """Retrieve historical demand records."""

    get_forecast_ngo(ngo_id)

    if start_date is not None:
        validate_calendar_date(start_date)

    if end_date is not None:
        validate_calendar_date(end_date)

    if start_date is not None and end_date is not None and start_date > end_date:
        raise ValidationError("start_date cannot be after end_date.")

    statement = select(NGODailyDemand).where(NGODailyDemand.ngo_id == ngo_id)

    if start_date is not None:
        statement = statement.where(NGODailyDemand.demand_date >= start_date)

    if end_date is not None:
        statement = statement.where(NGODailyDemand.demand_date <= end_date)

    statement = statement.order_by(NGODailyDemand.demand_date.desc())

    records = db.session.scalars(statement).all()

    return [serialize_daily_demand(record) for record in records]


def load_historical_window(
    ngo_id: UUID,
    forecast_date: date,
) -> tuple[list[date], dict[date, int]]:
    """Load the exact preceding thirty calendar days."""

    validate_calendar_date(forecast_date)

    if forecast_date < date.min + timedelta(days=HISTORY_WINDOW_DAYS):
        raise ValidationError(
            "Forecast date does not support the required historical window."
        )

    start_date = forecast_date - timedelta(days=HISTORY_WINDOW_DAYS)

    expected_dates = [
        start_date + timedelta(days=index) for index in range(HISTORY_WINDOW_DAYS)
    ]

    statement = (
        select(NGODailyDemand)
        .where(
            NGODailyDemand.ngo_id == ngo_id,
            NGODailyDemand.demand_date >= start_date,
            NGODailyDemand.demand_date < forecast_date,
        )
        .order_by(NGODailyDemand.demand_date.asc())
        .execution_options(populate_existing=True)
    )

    records = db.session.scalars(statement).all()

    today = get_local_date()

    demand_by_date = {
        record.demand_date: record.actual_meal_demand
        for record in records
        if record.demand_date < today
    }

    return expected_dates, demand_by_date


def get_demand_history_status(
    ngo_id: UUID,
    forecast_date: date,
) -> dict:
    """Check historical completeness for a forecast."""

    get_forecast_ngo(ngo_id)

    expected_dates, demand_by_date = load_historical_window(
        ngo_id,
        forecast_date,
    )

    missing_dates = [
        value.isoformat() for value in expected_dates if value not in demand_by_date
    ]

    return {
        "ngo_id": str(ngo_id),
        "forecast_date": forecast_date.isoformat(),
        "history_start_date": expected_dates[0].isoformat(),
        "history_end_date": expected_dates[-1].isoformat(),
        "required_days": HISTORY_WINDOW_DAYS,
        "available_days": len(demand_by_date),
        "missing_days": len(missing_dates),
        "missing_dates": missing_dates,
        "history_complete": not missing_dates,
    }


def extract_historical_demand_features(
    ngo_id: UUID,
    forecast_date: date,
) -> dict:
    """Calculate historical features matching model training."""

    get_forecast_ngo(ngo_id)

    expected_dates, demand_by_date = load_historical_window(
        ngo_id,
        forecast_date,
    )

    missing_dates = [
        value.isoformat() for value in expected_dates if value not in demand_by_date
    ]

    if missing_dates:
        raise ConflictError(
            "Thirty consecutive completed days of historical demand are required.",
            details={
                "required_days": HISTORY_WINDOW_DAYS,
                "available_days": len(demand_by_date),
                "missing_dates": missing_dates,
            },
        )

    values = [demand_by_date[value] for value in expected_dates]

    return {
        "previous_day_demand": values[-1],
        "previous_week_avg_demand": round(
            sum(values[-7:]) / 7,
            2,
        ),
        "previous_month_avg_demand": round(
            sum(values) / HISTORY_WINDOW_DAYS,
            2,
        ),
    }


def predict_ngo_demand_from_history(
    ngo_id: UUID,
    forecast_date: date,
    *,
    is_holiday: bool,
) -> dict:
    """Generate an operational forecast from completed history."""

    try:
        validate_calendar_date(forecast_date)

        if forecast_date != get_local_date():
            raise ValidationError(
                "The operational forecast date must be "
                "the current Indian calendar date."
            )

        get_forecast_ngo(
            ngo_id,
            for_update=True,
        )

        historical_features = extract_historical_demand_features(
            ngo_id,
            forecast_date,
        )

        return predict_ngo_demand(
            ngo_id=ngo_id,
            forecast_date=forecast_date,
            historical_features=historical_features,
            is_holiday=is_holiday,
        )

    except Exception:
        db.session.rollback()
        raise
