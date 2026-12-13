"""NGO demand prediction and persistence services."""

import math
from datetime import UTC, date, datetime
from numbers import Real
from uuid import UUID

from sqlalchemy import select

from app.core.exceptions import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ServiceUnavailableError,
    ValidationError,
)
from app.extensions import db
from app.ml.loader import get_ngo_demand_predictor
from app.models import (
    Address,
    City,
    DemandPrediction,
    NGOProfile,
    User,
)
from ml_artifacts.ngo_demand.foodbridge_ngo_demand_v1.src.validation import (
    validate_input,
)

MODEL_VERSION = "foodbridge_ngo_demand_v1"

CATEGORY_FEATURES = (
    "city",
    "ngo_type",
    "beneficiary_group",
)

HISTORICAL_FEATURES = (
    "previous_day_demand",
    "previous_week_avg_demand",
    "previous_month_avg_demand",
)


def get_forecast_ngo(
    ngo_id: UUID,
    *,
    for_update: bool = False,
) -> NGOProfile:
    """Retrieve an NGO eligible for demand forecasting."""

    statement = (
        select(NGOProfile)
        .where(NGOProfile.id == ngo_id)
        .execution_options(populate_existing=True)
    )

    if for_update:
        statement = statement.with_for_update()

    ngo = db.session.scalar(statement)

    if ngo is None:
        raise NotFoundError("NGO profile not found.")

    user = db.session.get(User, ngo.user_id)

    if not ngo.is_active or user is None or not user.is_active:
        raise ForbiddenError("NGO account is inactive.")

    if not ngo.is_verified:
        raise ForbiddenError(
            "NGO profile must be verified before generating demand predictions."
        )

    if ngo.address_id is None:
        raise ConflictError("NGO address is required for demand prediction.")

    if ngo.daily_capacity_meals <= 0:
        raise ConflictError("NGO must have a positive daily meal capacity.")

    return ngo


def get_ngo_city(ngo: NGOProfile) -> str:
    """Retrieve the city associated with an NGO."""

    address = db.session.get(
        Address,
        ngo.address_id,
    )

    if address is None:
        raise ConflictError("NGO address could not be found.")

    city = db.session.get(
        City,
        address.city_id,
    )

    if city is None:
        raise ConflictError("NGO city could not be found.")

    return city.name


def category_key(value: str) -> str:
    """Normalize category formatting for comparison."""

    return " ".join(
        value.strip().replace("_", " ").replace("-", " ").casefold().split()
    )


def normalize_demand_categories(
    features: dict,
    metadata: dict,
) -> dict:
    """Convert supported categories to trained model values."""

    normalized = dict(features)

    vocabulary = metadata["category_vocabulary"]

    for feature in CATEGORY_FEATURES:
        value = normalized.get(feature)

        if not isinstance(value, str):
            raise ValidationError(f"{feature} must be a string.")

        supported_values = {
            category_key(category): category for category in vocabulary[feature]
        }

        key = category_key(value)

        if key not in supported_values:
            raise ValidationError(
                f"Unsupported category for {feature}: {value}",
                details={
                    "feature": feature,
                    "received": value,
                    "supported_values": vocabulary[feature],
                },
            )

        normalized[feature] = supported_values[key]

    return normalized


def serialize_demand_prediction(
    prediction: DemandPrediction,
) -> dict:
    """Serialize a persisted NGO demand forecast."""

    return {
        "id": str(prediction.id),
        "ngo_id": str(prediction.ngo_id),
        "forecast_date": (prediction.forecast_date.isoformat()),
        "predicted_meal_demand": (prediction.predicted_meal_demand),
        "input_features": prediction.input_features,
        "model_version": prediction.model_version,
        "forecast_horizon_days": 1,
        "predicted_at": (prediction.predicted_at.isoformat()),
        "created_at": (prediction.created_at.isoformat()),
    }


def build_demand_input(
    ngo: NGOProfile,
    forecast_date: date,
    historical_features: dict,
    *,
    is_holiday: bool,
) -> dict:
    """Build model inputs from profile and supplied history."""

    if type(forecast_date) is not date:
        raise ValidationError("forecast_date must be a calendar date.")

    if not isinstance(historical_features, dict):
        raise ValidationError("Historical features must be a dictionary.")

    expected = set(HISTORICAL_FEATURES)
    received = set(historical_features)

    if received != expected:
        raise ValidationError(
            "Invalid historical demand features.",
            details={
                "missing": sorted(expected - received),
                "unexpected": sorted(received - expected),
            },
        )

    if not isinstance(is_holiday, bool):
        raise ValidationError("is_holiday must be a boolean.")

    return {
        "city": get_ngo_city(ngo),
        "ngo_type": ngo.ngo_type,
        "beneficiary_group": ngo.beneficiary_group,
        "daily_capacity_meals": ngo.daily_capacity_meals,
        "current_beneficiaries": ngo.current_beneficiaries,
        "previous_day_demand": (historical_features["previous_day_demand"]),
        "previous_week_avg_demand": (historical_features["previous_week_avg_demand"]),
        "previous_month_avg_demand": (historical_features["previous_month_avg_demand"]),
        "day_of_week": forecast_date.weekday(),
        "month": forecast_date.month,
        "is_weekend": int(forecast_date.weekday() >= 5),
        "is_holiday": int(is_holiday),
    }


def predict_ngo_demand(
    ngo_id: UUID,
    forecast_date: date,
    historical_features: dict,
    *,
    is_holiday: bool,
) -> dict:
    """Generate and persist an NGO demand forecast."""

    try:
        ngo = get_forecast_ngo(
            ngo_id,
            for_update=True,
        )

        features = build_demand_input(
            ngo,
            forecast_date,
            historical_features,
            is_holiday=is_holiday,
        )

        try:
            predictor = get_ngo_demand_predictor()

        except Exception as exc:
            raise ServiceUnavailableError("NGO demand model is unavailable.") from exc

        if predictor.metadata.get("model_version") != MODEL_VERSION:
            raise ServiceUnavailableError("Unexpected NGO demand model version.")

        features = normalize_demand_categories(
            features,
            predictor.metadata,
        )

        try:
            features = validate_input(
                features,
                predictor.metadata,
            )

        except (ValueError, OverflowError) as exc:
            raise ValidationError(
                "Invalid NGO demand prediction input.",
                details={"reason": str(exc)},
            ) from exc

        now = datetime.now(UTC)

        try:
            result = predictor.predict(features)

        except Exception as exc:
            raise ServiceUnavailableError("NGO demand prediction failed.") from exc

        if not isinstance(result, dict):
            raise ServiceUnavailableError("Invalid demand prediction response.")

        predicted_demand = result.get("predicted_meal_demand")

        if (
            isinstance(predicted_demand, bool)
            or not isinstance(predicted_demand, Real)
            or not math.isfinite(float(predicted_demand))
            or predicted_demand < 0
        ):
            raise ServiceUnavailableError("Invalid predicted meal demand.")

        if (
            result.get("status") != "SUCCESS"
            or result.get("model_version") != MODEL_VERSION
            or result.get("forecast_horizon_days") != 1
        ):
            raise ServiceUnavailableError("Unexpected demand prediction result.")

        prediction = DemandPrediction(
            ngo_id=ngo.id,
            forecast_date=forecast_date,
            predicted_meal_demand=float(predicted_demand),
            input_features=features,
            model_version=result["model_version"],
            predicted_at=now,
        )

        db.session.add(prediction)
        db.session.flush()

        response = serialize_demand_prediction(prediction)

        db.session.commit()

        return response

    except Exception:
        db.session.rollback()
        raise


def get_latest_demand_prediction(
    ngo_id: UUID,
    forecast_date: date,
) -> dict:
    """Retrieve the latest prediction for a forecast date."""

    ngo = db.session.get(
        NGOProfile,
        ngo_id,
    )

    if ngo is None:
        raise NotFoundError("NGO profile not found.")

    statement = (
        select(DemandPrediction)
        .where(
            DemandPrediction.ngo_id == ngo_id,
            DemandPrediction.forecast_date == forecast_date,
        )
        .order_by(
            DemandPrediction.predicted_at.desc(),
            DemandPrediction.id.desc(),
        )
        .limit(1)
    )

    prediction = db.session.scalar(statement)

    if prediction is None:
        raise NotFoundError(
            "No demand prediction found for the requested forecast date."
        )

    return serialize_demand_prediction(prediction)


def get_ngo_demand_history(
    ngo_id: UUID,
    *,
    forecast_date: date | None = None,
) -> list[dict]:
    """Retrieve historical NGO demand predictions."""

    ngo = db.session.get(
        NGOProfile,
        ngo_id,
    )

    if ngo is None:
        raise NotFoundError("NGO profile not found.")

    statement = select(DemandPrediction).where(DemandPrediction.ngo_id == ngo_id)

    if forecast_date is not None:
        statement = statement.where(DemandPrediction.forecast_date == forecast_date)

    statement = statement.order_by(
        DemandPrediction.predicted_at.desc(),
        DemandPrediction.id.desc(),
    )

    predictions = db.session.scalars(statement).all()

    return [serialize_demand_prediction(prediction) for prediction in predictions]
