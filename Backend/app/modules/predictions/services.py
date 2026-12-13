"""Application services for ML prediction APIs."""

from datetime import date, timedelta
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.core.exceptions import (
    ForbiddenError,
    NotFoundError,
    ValidationError,
)
from app.extensions import db
from app.models import (
    DemandPrediction,
    Donation,
    DonationItem,
    NGODailyDemand,
    NGOProfile,
    UrgencyPrediction,
    User,
    UserRole,
)
from app.modules.donations.lifecycle import (
    is_donation_expired,
)
from app.modules.donors.services import (
    get_donor_profile,
)
from app.modules.ngos.services import get_ngo_profile
from app.modules.predictions.demand import (
    get_forecast_ngo,
    get_latest_demand_prediction,
    serialize_demand_prediction,
)
from app.modules.predictions.demand_history import (
    create_daily_demand,
    get_daily_demand,
    get_demand_history_status,
    get_local_date,
    predict_ngo_demand_from_history,
    serialize_daily_demand,
    update_daily_demand,
)
from app.modules.predictions.urgency import (
    aggregate_urgency_results,
    predict_donation_urgency,
    serialize_urgency_prediction,
)


def get_accessible_donation(
    user: User,
    donation_id: UUID,
    *,
    for_update: bool = False,
    require_verified: bool = False,
) -> Donation:
    """Retrieve a donation accessible to the current user."""

    statement = (
        select(Donation)
        .options(selectinload(Donation.items))
        .where(Donation.id == donation_id)
        .execution_options(populate_existing=True)
    )

    if user.role == UserRole.DONOR.value:
        donor = get_donor_profile(user)

        statement = statement.where(Donation.donor_id == donor.id)

    elif user.role != UserRole.ADMIN.value:
        raise ForbiddenError("You do not have permission to access predictions.")

    if for_update:
        statement = statement.with_for_update()

    donation = db.session.scalar(statement)

    if donation is None:
        raise NotFoundError("Donation not found.")

    if user.role == UserRole.DONOR.value and require_verified and not donor.is_verified:
        raise ForbiddenError(
            "Donor profile must be verified before generating predictions."
        )

    return donation


def generate_urgency_prediction(
    user: User,
    donation_id: UUID,
) -> dict:
    """Generate an authorized urgency prediction."""

    try:
        get_accessible_donation(
            user,
            donation_id,
            for_update=True,
            require_verified=True,
        )

        return predict_donation_urgency(
            donation_id,
            apply_lifecycle=True,
        )

    except Exception:
        db.session.rollback()
        raise


def urgency_prediction_statement(
    donation_id: UUID,
):
    """Build the base prediction query."""

    return (
        select(UrgencyPrediction)
        .join(
            DonationItem,
            UrgencyPrediction.donation_item_id == DonationItem.id,
        )
        .where(DonationItem.donation_id == donation_id)
    )


def get_latest_urgency_prediction(
    user: User,
    donation_id: UUID,
) -> dict:
    """Retrieve the latest complete prediction batch."""

    donation = get_accessible_donation(
        user,
        donation_id,
        for_update=True,
    )

    latest_timestamp = db.session.scalar(
        select(func.max(UrgencyPrediction.predicted_at))
        .join(
            DonationItem,
            UrgencyPrediction.donation_item_id == DonationItem.id,
        )
        .where(DonationItem.donation_id == donation_id)
    )

    if latest_timestamp is None:
        raise NotFoundError("No urgency predictions found for this donation.")

    statement = (
        urgency_prediction_statement(donation_id)
        .where(UrgencyPrediction.predicted_at == latest_timestamp)
        .order_by(UrgencyPrediction.donation_item_id)
    )

    predictions = db.session.scalars(statement).all()

    items = [serialize_urgency_prediction(prediction) for prediction in predictions]

    summary = aggregate_urgency_results(items)

    current_item_ids = {item.id for item in donation.items}

    predicted_item_ids = {prediction.donation_item_id for prediction in predictions}

    complete_batch = current_item_ids == predicted_item_ids and len(predictions) == len(
        current_item_ids
    )

    deadline_changed = any(
        abs(
            (
                donation.pickup_deadline
                - (
                    prediction.predicted_at
                    + timedelta(
                        hours=prediction.input_features["pickup_deadline_hours"]
                    )
                )
            ).total_seconds()
        )
        > 0.001
        for prediction in predictions
    )

    return {
        "donation_id": str(donation.id),
        "donation_status": donation.status,
        "predicted_at": latest_timestamp.isoformat(),
        "model_version": predictions[0].model_version,
        "summary": summary,
        "complete_batch": complete_batch,
        "is_stale": (
            not complete_batch or deadline_changed or is_donation_expired(donation)
        ),
        "items": items,
    }


def list_urgency_prediction_history(
    user: User,
    donation_id: UUID,
    filters: dict,
) -> dict:
    """Retrieve paginated prediction history."""

    donation = get_accessible_donation(
        user,
        donation_id,
        for_update=True,
    )

    statement = urgency_prediction_statement(donation_id).order_by(
        UrgencyPrediction.predicted_at.desc(),
        UrgencyPrediction.id.desc(),
    )

    pagination = db.paginate(
        statement,
        page=filters["page"],
        per_page=filters["per_page"],
        max_per_page=100,
        error_out=False,
    )

    return {
        "donation_id": str(donation.id),
        "donation_status": donation.status,
        "predictions": [
            serialize_urgency_prediction(prediction) for prediction in pagination.items
        ],
        "pagination": {
            "page": pagination.page,
            "per_page": pagination.per_page,
            "total": pagination.total,
            "total_pages": pagination.pages,
            "has_next": pagination.has_next,
            "has_previous": pagination.has_prev,
        },
    }


def resolve_demand_ngo(
    user: User,
    ngo_id: UUID | None = None,
    *,
    ngo_only: bool = False,
) -> NGOProfile:
    """Resolve an NGO accessible to the authenticated user."""

    if user.role == UserRole.NGO.value:
        profile = get_ngo_profile(user)

        if ngo_id is not None and ngo_id != profile.id:
            raise NotFoundError("NGO profile not found.")

        return get_forecast_ngo(profile.id)

    if user.role == UserRole.ADMIN.value:
        if ngo_only:
            raise ForbiddenError("Only NGOs can manage their daily demand records.")

        if ngo_id is None:
            raise ValidationError("ngo_id is required for administrator access.")

        return get_forecast_ngo(ngo_id)

    raise ForbiddenError("You do not have permission to access NGO demand.")


def serialize_pagination(pagination) -> dict:
    """Serialize pagination metadata."""

    return {
        "page": pagination.page,
        "per_page": pagination.per_page,
        "total": pagination.total,
        "total_pages": pagination.pages,
        "has_next": pagination.has_next,
        "has_previous": pagination.has_prev,
    }


def create_ngo_daily_demand(
    user: User,
    data: dict,
    *,
    ngo_id: UUID | None = None,
) -> dict:
    """Create an authorized daily demand record."""

    ngo = resolve_demand_ngo(
        user,
        ngo_id,
        ngo_only=True,
    )

    payload = dict(data)
    demand_date = payload.pop("demand_date")

    return create_daily_demand(
        ngo.id,
        demand_date,
        payload,
    )


def update_ngo_daily_demand(
    user: User,
    demand_date: date,
    data: dict,
    *,
    ngo_id: UUID | None = None,
) -> dict:
    """Update an authorized daily demand record."""

    ngo = resolve_demand_ngo(
        user,
        ngo_id,
        ngo_only=True,
    )

    return update_daily_demand(
        ngo.id,
        demand_date,
        data,
    )


def get_ngo_daily_demand(
    user: User,
    demand_date: date,
    *,
    ngo_id: UUID | None = None,
) -> dict:
    """Retrieve an authorized daily demand record."""

    ngo = resolve_demand_ngo(
        user,
        ngo_id,
    )

    return get_daily_demand(
        ngo.id,
        demand_date,
    )


def list_ngo_daily_demand(
    user: User,
    filters: dict,
) -> dict:
    """Retrieve paginated daily demand history."""

    ngo = resolve_demand_ngo(
        user,
        filters.get("ngo_id"),
    )

    start_date = filters.get("start_date")
    end_date = filters.get("end_date")

    if start_date is not None and end_date is not None and start_date > end_date:
        raise ValidationError("start_date cannot be after end_date.")

    statement = select(NGODailyDemand).where(NGODailyDemand.ngo_id == ngo.id)

    if start_date is not None:
        statement = statement.where(NGODailyDemand.demand_date >= start_date)

    if end_date is not None:
        statement = statement.where(NGODailyDemand.demand_date <= end_date)

    statement = statement.order_by(
        NGODailyDemand.demand_date.desc(),
        NGODailyDemand.id.desc(),
    )

    pagination = db.paginate(
        statement,
        page=filters["page"],
        per_page=filters["per_page"],
        max_per_page=100,
        error_out=False,
    )

    return {
        "ngo_id": str(ngo.id),
        "records": [serialize_daily_demand(record) for record in pagination.items],
        "pagination": serialize_pagination(pagination),
    }


def get_ngo_forecast_readiness(
    user: User,
    filters: dict,
) -> dict:
    """Check authorized NGO historical readiness."""

    ngo = resolve_demand_ngo(
        user,
        filters.get("ngo_id"),
    )

    today = get_local_date()

    forecast_date = filters.get(
        "forecast_date",
        today,
    )

    result = get_demand_history_status(
        ngo.id,
        forecast_date,
    )

    result["operational_date_valid"] = forecast_date == today

    result["history_ready_for_forecast"] = (
        result["history_complete"] and result["operational_date_valid"]
    )

    return result


def generate_ngo_demand_prediction(
    user: User,
    data: dict,
    *,
    ngo_id: UUID | None = None,
) -> dict:
    """Generate an authorized automatic demand forecast."""

    ngo = resolve_demand_ngo(
        user,
        ngo_id,
    )

    forecast_date = data.get(
        "forecast_date",
        get_local_date(),
    )

    return predict_ngo_demand_from_history(
        ngo.id,
        forecast_date,
        is_holiday=data["is_holiday"],
    )


def get_latest_ngo_demand_prediction(
    user: User,
    filters: dict,
) -> dict:
    """Retrieve the latest authorized demand forecast."""

    ngo = resolve_demand_ngo(
        user,
        filters.get("ngo_id"),
    )

    forecast_date = filters.get(
        "forecast_date",
        get_local_date(),
    )

    return get_latest_demand_prediction(
        ngo.id,
        forecast_date,
    )


def list_ngo_demand_predictions(
    user: User,
    filters: dict,
) -> dict:
    """Retrieve paginated NGO forecast history."""

    ngo = resolve_demand_ngo(
        user,
        filters.get("ngo_id"),
    )

    statement = select(DemandPrediction).where(DemandPrediction.ngo_id == ngo.id)

    forecast_date = filters.get("forecast_date")

    if forecast_date is not None:
        statement = statement.where(DemandPrediction.forecast_date == forecast_date)

    statement = statement.order_by(
        DemandPrediction.predicted_at.desc(),
        DemandPrediction.id.desc(),
    )

    pagination = db.paginate(
        statement,
        page=filters["page"],
        per_page=filters["per_page"],
        max_per_page=100,
        error_out=False,
    )

    return {
        "ngo_id": str(ngo.id),
        "predictions": [
            serialize_demand_prediction(prediction) for prediction in pagination.items
        ],
        "pagination": serialize_pagination(pagination),
    }
