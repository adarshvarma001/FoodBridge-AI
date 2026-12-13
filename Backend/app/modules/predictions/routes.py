"""API routes for FoodBridge AI predictions."""

from datetime import date

from flask import Blueprint, g, request

from app.core.exceptions import ValidationError
from app.core.responses import success_response
from app.models import UserRole
from app.modules.auth.decorators import roles_required
from app.modules.predictions.schemas import (
    CreateDailyDemandSchema,
    DailyDemandQuerySchema,
    DemandForecastQuerySchema,
    DemandPredictionHistoryQuerySchema,
    GenerateDemandPredictionSchema,
    NGOAccessQuerySchema,
    PredictionHistoryQuerySchema,
    UpdateDailyDemandSchema,
)
from app.modules.predictions.services import (
    create_ngo_daily_demand,
    generate_ngo_demand_prediction,
    generate_urgency_prediction,
    get_latest_ngo_demand_prediction,
    get_latest_urgency_prediction,
    get_ngo_daily_demand,
    get_ngo_forecast_readiness,
    list_ngo_daily_demand,
    list_ngo_demand_predictions,
    list_urgency_prediction_history,
    update_ngo_daily_demand,
)

# ==========================================
# BLUEPRINT INITIALIZATION
# ==========================================

predictions_bp = Blueprint(
    "predictions",
    __name__,
)


# ==========================================
# SCHEMA INITIALIZATION
# ==========================================

history_query_schema = PredictionHistoryQuerySchema()

ngo_access_schema = NGOAccessQuerySchema()

create_daily_demand_schema = CreateDailyDemandSchema()

update_daily_demand_schema = UpdateDailyDemandSchema()

daily_demand_query_schema = DailyDemandQuerySchema()

demand_forecast_query_schema = DemandForecastQuerySchema()

demand_prediction_history_schema = DemandPredictionHistoryQuerySchema()

generate_demand_schema = GenerateDemandPredictionSchema()


# ==========================================
# REQUEST VALIDATION HELPERS
# ==========================================


def load_demand_json(schema) -> dict:
    """Validate a JSON object request."""

    payload = request.get_json()

    if not isinstance(payload, dict):
        raise ValidationError("Request body must be a JSON object.")

    return schema.load(payload)


def load_demand_query(schema) -> dict:
    """Validate query parameters without duplicate values."""

    for key in request.args:
        if len(request.args.getlist(key)) != 1:
            raise ValidationError(f"Duplicate query parameter: {key}")

    return schema.load(request.args.to_dict())


def parse_demand_date(value: str) -> date:
    """Parse a strict ISO calendar date."""

    try:
        parsed = date.fromisoformat(value)

    except ValueError as exc:
        raise ValidationError("Date must use YYYY-MM-DD format.") from exc

    if parsed.isoformat() != value:
        raise ValidationError("Date must use YYYY-MM-DD format.")

    return parsed


# ==========================================
# DONATION URGENCY PREDICTION APIs
# ==========================================


@predictions_bp.post("/urgency/<uuid:donation_id>")
@roles_required(
    UserRole.DONOR,
    UserRole.ADMIN,
)
def generate_urgency(donation_id):
    """Generate and persist donation urgency predictions."""

    result = generate_urgency_prediction(
        g.current_user,
        donation_id,
    )

    return success_response(
        message="Urgency prediction completed successfully.",
        data=result,
        status_code=201,
    )


@predictions_bp.get("/urgency/<uuid:donation_id>")
@roles_required(
    UserRole.DONOR,
    UserRole.ADMIN,
)
def latest_urgency(donation_id):
    """Retrieve the latest urgency prediction batch."""

    result = get_latest_urgency_prediction(
        g.current_user,
        donation_id,
    )

    return success_response(
        message="Urgency prediction retrieved successfully.",
        data=result,
    )


@predictions_bp.get("/urgency/<uuid:donation_id>/history")
@roles_required(
    UserRole.DONOR,
    UserRole.ADMIN,
)
def urgency_history(donation_id):
    """Retrieve paginated urgency prediction history."""

    filters = history_query_schema.load(request.args.to_dict())

    result = list_urgency_prediction_history(
        g.current_user,
        donation_id,
        filters,
    )

    return success_response(
        message="Urgency prediction history retrieved successfully.",
        data=result,
    )


# ==========================================
# NGO DAILY DEMAND MANAGEMENT APIs
# ==========================================


@predictions_bp.post("/demand/daily")
@roles_required(UserRole.NGO)
def create_daily_demand_record():
    """Create an NGO daily demand record."""

    access = load_demand_query(ngo_access_schema)

    data = load_demand_json(create_daily_demand_schema)

    result = create_ngo_daily_demand(
        g.current_user,
        data,
        ngo_id=access.get("ngo_id"),
    )

    return success_response(
        message="Daily demand recorded successfully.",
        data=result,
        status_code=201,
    )


@predictions_bp.get("/demand/daily")
@roles_required(
    UserRole.NGO,
    UserRole.ADMIN,
)
def daily_demand_history():
    """Retrieve paginated daily demand history."""

    filters = load_demand_query(daily_demand_query_schema)

    result = list_ngo_daily_demand(
        g.current_user,
        filters,
    )

    return success_response(
        message="Daily demand history retrieved successfully.",
        data=result,
    )


@predictions_bp.get("/demand/daily/<demand_date>")
@roles_required(
    UserRole.NGO,
    UserRole.ADMIN,
)
def daily_demand_detail(demand_date):
    """Retrieve daily demand for a particular date."""

    access = load_demand_query(ngo_access_schema)

    result = get_ngo_daily_demand(
        g.current_user,
        parse_demand_date(demand_date),
        ngo_id=access.get("ngo_id"),
    )

    return success_response(
        message="Daily demand retrieved successfully.",
        data=result,
    )


@predictions_bp.patch("/demand/daily/<demand_date>")
@roles_required(UserRole.NGO)
def correct_daily_demand_record(demand_date):
    """Correct an existing daily demand record."""

    access = load_demand_query(ngo_access_schema)

    data = load_demand_json(update_daily_demand_schema)

    result = update_ngo_daily_demand(
        g.current_user,
        parse_demand_date(demand_date),
        data,
        ngo_id=access.get("ngo_id"),
    )

    return success_response(
        message="Daily demand updated successfully.",
        data=result,
    )


# ==========================================
# NGO DEMAND FORECAST READINESS API
# ==========================================


@predictions_bp.get("/demand/readiness")
@roles_required(
    UserRole.NGO,
    UserRole.ADMIN,
)
def demand_forecast_readiness():
    """Check NGO historical forecasting readiness."""

    filters = load_demand_query(demand_forecast_query_schema)

    result = get_ngo_forecast_readiness(
        g.current_user,
        filters,
    )

    return success_response(
        message="Demand forecast readiness retrieved successfully.",
        data=result,
    )


# ==========================================
# NGO DEMAND PREDICTION APIs
# ==========================================


@predictions_bp.post("/demand/generate")
@roles_required(
    UserRole.NGO,
    UserRole.ADMIN,
)
def generate_demand_prediction():
    """Generate an automatic NGO demand forecast."""

    access = load_demand_query(ngo_access_schema)

    data = load_demand_json(generate_demand_schema)

    result = generate_ngo_demand_prediction(
        g.current_user,
        data,
        ngo_id=access.get("ngo_id"),
    )

    return success_response(
        message="Demand prediction completed successfully.",
        data=result,
        status_code=201,
    )


@predictions_bp.get("/demand/latest")
@roles_required(
    UserRole.NGO,
    UserRole.ADMIN,
)
def latest_demand_prediction():
    """Retrieve the latest NGO demand forecast."""

    filters = load_demand_query(demand_forecast_query_schema)

    result = get_latest_ngo_demand_prediction(
        g.current_user,
        filters,
    )

    return success_response(
        message="Demand prediction retrieved successfully.",
        data=result,
    )


@predictions_bp.get("/demand/history")
@roles_required(
    UserRole.NGO,
    UserRole.ADMIN,
)
def demand_prediction_history():
    """Retrieve paginated NGO demand predictions."""

    filters = load_demand_query(demand_prediction_history_schema)

    result = list_ngo_demand_predictions(
        g.current_user,
        filters,
    )

    return success_response(
        message="Demand prediction history retrieved successfully.",
        data=result,
    )
