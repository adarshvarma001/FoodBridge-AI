"""NGO demand and capacity calculation for food allocation."""

from datetime import datetime
from decimal import Decimal
from math import ceil, isfinite
from uuid import UUID

from sqlalchemy import func, select

from app.extensions import db
from app.models import (
    Allocation,
    AllocationItem,
    AllocationStatus,
)

ACTIVE_RESERVATION_STATUSES = (
    AllocationStatus.PENDING.value,
    AllocationStatus.ACCEPTED.value,
    AllocationStatus.IN_DELIVERY.value,
)
from app.core.exceptions import (
    ConflictError,
    NotFoundError,
    ValidationError,
)
from app.modules.inventory.services import (
    aggregate_available_inventory,
)
from app.modules.predictions.demand import (
    MODEL_VERSION,
    get_forecast_ngo,
    get_latest_demand_prediction,
)
from app.modules.predictions.demand_history import (
    get_local_date,
)

ML_PREDICTION = "ML_PREDICTION"
BENEFICIARY_FALLBACK = "BENEFICIARY_FALLBACK"


def normalize_predicted_demand(value) -> int:
    """Convert a valid demand prediction into whole meals."""

    if type(value) not in (int, float):
        raise ConflictError("Invalid stored demand prediction.")

    if value < 0:
        raise ConflictError("Predicted meal demand cannot be negative.")

    if isinstance(value, float) and not isfinite(value):
        raise ConflictError("Predicted meal demand must be finite.")

    return ceil(value)


def resolve_gross_demand(ngo_id: UUID) -> dict:
    """Resolve today's gross demand for an operational NGO."""

    ngo = get_forecast_ngo(ngo_id)

    operational_date = get_local_date()

    try:
        prediction = get_latest_demand_prediction(
            ngo.id,
            operational_date,
        )

    except NotFoundError:
        return {
            "ngo_id": str(ngo.id),
            "organization_name": ngo.organization_name,
            "operational_date": operational_date.isoformat(),
            "demand_source": BENEFICIARY_FALLBACK,
            "gross_demand_meals": ngo.current_beneficiaries,
            "predicted_meal_demand": None,
            "current_beneficiaries": ngo.current_beneficiaries,
            "daily_capacity_meals": ngo.daily_capacity_meals,
            "prediction_id": None,
            "model_version": None,
            "predicted_at": None,
        }

    if prediction["model_version"] != MODEL_VERSION:
        raise ConflictError("Unsupported stored demand model version.")

    predicted_demand = prediction["predicted_meal_demand"]

    gross_demand = normalize_predicted_demand(predicted_demand)

    return {
        "ngo_id": str(ngo.id),
        "organization_name": ngo.organization_name,
        "operational_date": operational_date.isoformat(),
        "demand_source": ML_PREDICTION,
        "gross_demand_meals": gross_demand,
        "predicted_meal_demand": predicted_demand,
        "current_beneficiaries": ngo.current_beneficiaries,
        "daily_capacity_meals": ngo.daily_capacity_meals,
        "prediction_id": prediction["id"],
        "model_version": prediction["model_version"],
        "predicted_at": prediction["predicted_at"],
    }


def resolve_available_inventory(
    ngo_id: UUID,
    *,
    as_of: datetime | None = None,
) -> dict:
    """Retrieve available inventory for an operational NGO."""

    ngo = get_forecast_ngo(ngo_id)

    inventory = aggregate_available_inventory(
        ngo.id,
        as_of=as_of,
    )

    return {
        "ngo_id": str(ngo.id),
        "inventory_as_of": inventory["as_of"],
        "available_inventory_meals": inventory["available_meals"],
        "available_inventory_batches": inventory["available_batches"],
        "available_inventory_quantity_kg": inventory["quantity_kg"],
        "earliest_inventory_expiry": inventory["earliest_expiry"],
        "inventory_categories": inventory["categories"],
    }


def resolve_demand_after_inventory(
    ngo_id: UUID,
    *,
    as_of: datetime | None = None,
) -> dict:
    """Calculate unmet meal demand before incoming reservations."""

    demand = resolve_gross_demand(ngo_id)

    inventory = resolve_available_inventory(
        ngo_id,
        as_of=as_of,
    )

    gross_demand = demand["gross_demand_meals"]

    available_meals = inventory["available_inventory_meals"]

    unmet_demand = max(
        0,
        gross_demand - available_meals,
    )

    surplus_inventory = max(
        0,
        available_meals - gross_demand,
    )

    return {
        **demand,
        **inventory,
        "unmet_demand_before_reservations": unmet_demand,
        "surplus_inventory_meals": surplus_inventory,
    }


def resolve_incoming_reservations(ngo_id: UUID) -> dict:
    """Calculate outstanding food reservations for an NGO."""

    ngo = get_forecast_ngo(ngo_id)

    statement = (
        select(
            Allocation.status,
            func.count(func.distinct(Allocation.id)).label("allocation_count"),
            func.sum(AllocationItem.allocated_meals).label("reserved_meals"),
            func.sum(AllocationItem.allocated_quantity_kg).label(
                "reserved_quantity_kg"
            ),
        )
        .select_from(Allocation)
        .join(
            AllocationItem,
            AllocationItem.allocation_id == Allocation.id,
        )
        .where(
            Allocation.ngo_id == ngo.id,
            Allocation.status.in_(ACTIVE_RESERVATION_STATUSES),
        )
        .group_by(Allocation.status)
    )

    rows = db.session.execute(statement).mappings().all()

    breakdown = {
        status: {
            "status": status,
            "allocation_count": 0,
            "reserved_meals": 0,
            "reserved_quantity_kg": "0.00",
        }
        for status in ACTIVE_RESERVATION_STATUSES
    }

    total_allocations = 0
    total_meals = 0
    total_quantity = Decimal("0.00")

    for row in rows:
        allocation_count = int(row["allocation_count"])

        reserved_meals = int(row["reserved_meals"])

        reserved_quantity = Decimal(row["reserved_quantity_kg"])

        breakdown[row["status"]] = {
            "status": row["status"],
            "allocation_count": allocation_count,
            "reserved_meals": reserved_meals,
            "reserved_quantity_kg": format(
                reserved_quantity,
                ".2f",
            ),
        }

        total_allocations += allocation_count
        total_meals += reserved_meals
        total_quantity += reserved_quantity

    return {
        "ngo_id": str(ngo.id),
        "incoming_allocation_count": total_allocations,
        "incoming_reserved_meals": total_meals,
        "incoming_reserved_quantity_kg": format(
            total_quantity,
            ".2f",
        ),
        "reservation_breakdown": list(breakdown.values()),
    }


def resolve_demand_after_reservations(
    ngo_id: UUID,
    *,
    as_of: datetime | None = None,
) -> dict:
    """Calculate unmet demand after stock and reservations."""

    demand = resolve_demand_after_inventory(
        ngo_id,
        as_of=as_of,
    )

    reservations = resolve_incoming_reservations(ngo_id)

    gross_demand = demand["gross_demand_meals"]

    available_inventory = demand["available_inventory_meals"]

    incoming_meals = reservations["incoming_reserved_meals"]

    total_covered_meals = available_inventory + incoming_meals

    unmet_demand = max(
        0,
        gross_demand - total_covered_meals,
    )

    surplus_meals = max(
        0,
        total_covered_meals - gross_demand,
    )

    return {
        **demand,
        **reservations,
        "total_covered_meals": total_covered_meals,
        "unmet_demand_after_reservations": unmet_demand,
        "surplus_after_reservations_meals": surplus_meals,
    }


def calculate_effective_demand(
    gross_demand_meals: int,
    daily_capacity_meals: int,
    available_inventory_meals: int,
    incoming_reserved_meals: int,
) -> dict:
    """Calculate capacity-constrained allocatable meal demand."""

    values = {
        "gross_demand_meals": gross_demand_meals,
        "daily_capacity_meals": daily_capacity_meals,
        "available_inventory_meals": available_inventory_meals,
        "incoming_reserved_meals": incoming_reserved_meals,
    }

    for field, value in values.items():
        if type(value) is not int or value < 0:
            raise ValidationError(f"{field} must be a non-negative integer.")

    total_covered_meals = available_inventory_meals + incoming_reserved_meals

    unmet_demand = max(
        0,
        gross_demand_meals - total_covered_meals,
    )

    remaining_capacity = max(
        0,
        daily_capacity_meals - total_covered_meals,
    )

    effective_demand = min(
        unmet_demand,
        remaining_capacity,
    )

    capacity_excess = max(
        0,
        total_covered_meals - daily_capacity_meals,
    )

    capacity_utilization = (
        round(
            total_covered_meals / daily_capacity_meals,
            6,
        )
        if daily_capacity_meals > 0
        else None
    )

    return {
        "total_covered_meals": total_covered_meals,
        "unmet_demand_after_reservations": unmet_demand,
        "remaining_capacity_meals": remaining_capacity,
        "effective_demand_meals": effective_demand,
        "capacity_excess_meals": capacity_excess,
        "capacity_constrained_unmet_meals": (unmet_demand - effective_demand),
        "capacity_utilization": capacity_utilization,
        "can_receive_food": effective_demand > 0,
    }


def resolve_effective_demand(
    ngo_id: UUID,
    *,
    as_of: datetime | None = None,
) -> dict:
    """Resolve complete operational demand for NGO matching."""

    demand = resolve_demand_after_reservations(
        ngo_id,
        as_of=as_of,
    )

    effective = calculate_effective_demand(
        gross_demand_meals=demand["gross_demand_meals"],
        daily_capacity_meals=demand["daily_capacity_meals"],
        available_inventory_meals=demand["available_inventory_meals"],
        incoming_reserved_meals=demand["incoming_reserved_meals"],
    )

    return {
        **demand,
        **effective,
    }
