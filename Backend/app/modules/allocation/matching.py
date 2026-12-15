"""Intelligent NGO matching for surplus food donations."""

from datetime import UTC, datetime
from decimal import Decimal
from math import isfinite
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.core.exceptions import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ServiceUnavailableError,
    ValidationError,
)
from app.extensions import db
from app.ml.features import extract_urgency_features
from app.ml.loader import get_urgency_predictor
from app.models import (
    Donation,
    DonationStatus,
    DonorProfile,
    User,
    UserRole,
)
from app.modules.allocation.demand import (
    resolve_effective_demand,
)
from app.modules.allocation.geospatial import (
    DEFAULT_CANDIDATE_LIMIT,
    DEFAULT_SEARCH_RADIUS_KM,
    find_nearby_ngos_for_donation,
    validate_candidate_limit,
    validate_search_radius,
)
from app.modules.donations.lifecycle import (
    is_donation_expired,
)
from app.modules.predictions.services import (
    get_latest_urgency_prediction,
)

DEMAND_WEIGHT = 0.45
PROXIMITY_WEIGHT = 0.35
COMPATIBILITY_WEIGHT = 0.20

MATCHING_ALGORITHM_VERSION = "weighted_matching_v1"
URGENCY_MODEL_VERSION = "foodbridge_urgency_v1_scaled"
SUPPORTED_FOOD_CATEGORIES = frozenset(
    {
        "vegetarian",
        "non_vegetarian",
        "vegan",
        "bakery",
        "fruit",
        "packaged",
    }
)


def get_matching_donation(
    donation_id: UUID,
) -> Donation:
    """Retrieve a donation with its associated food items."""

    statement = (
        select(Donation)
        .options(selectinload(Donation.items))
        .where(Donation.id == donation_id)
        .execution_options(populate_existing=True)
    )

    donation = db.session.scalar(statement)

    if donation is None:
        raise NotFoundError("Donation not found.")

    return donation


def validate_matching_donor(
    donation: Donation,
) -> DonorProfile:
    """Ensure the donor remains operationally eligible."""

    donor = db.session.get(
        DonorProfile,
        donation.donor_id,
    )

    if donor is None:
        raise ConflictError("Donation donor profile is unavailable.")

    user = db.session.get(User, donor.user_id)

    if user is None or not user.is_active or user.role != UserRole.DONOR.value:
        raise ForbiddenError("Donation donor account is not operational.")

    if not donor.is_verified:
        raise ForbiddenError("Donation donor is not verified.")

    return donor


def validate_matching_donation(
    donation: Donation,
) -> None:
    """Validate donation lifecycle and basic eligibility."""

    if donation.status != DonationStatus.PRIORITIZED.value:
        raise ConflictError("Only prioritized donations can enter matching.")

    validate_matching_donor(donation)

    if not donation.items:
        raise ConflictError("Donation contains no food items.")

    if is_donation_expired(donation):
        raise ConflictError("Donation has expired.")


def resolve_matching_donation(
    donation_id: UUID,
) -> Donation:
    """Retrieve and validate a donation for matching."""

    donation = get_matching_donation(donation_id)

    validate_matching_donation(donation)

    return donation


def validate_matching_urgency(
    prediction: dict,
) -> None:
    """Validate stored urgency results before NGO matching."""

    if prediction.get("complete_batch") is not True:
        raise ConflictError("Urgency prediction batch is incomplete.")

    if prediction.get("is_stale") is not False:
        raise ConflictError(
            "Urgency prediction is stale. Generate a new prediction before matching."
        )

    if prediction.get("model_version") != URGENCY_MODEL_VERSION:
        raise ConflictError("Unsupported urgency prediction model version.")

    items = prediction.get("items")

    if not isinstance(items, list) or not items:
        raise ConflictError("Urgency prediction contains no food items.")

    for item in items:
        if item.get("model_version") != URGENCY_MODEL_VERSION:
            raise ConflictError("Unsupported item prediction model version.")

        if item.get("eligibility_status") != "ELIGIBLE":
            raise ConflictError("All donation items must be eligible before matching.")

        if item.get("urgency_level") not in (
            "HIGH",
            "MEDIUM",
            "LOW",
        ):
            raise ConflictError("Invalid food item urgency level.")


def resolve_matching_urgency(
    donation: Donation,
) -> dict:
    """Retrieve and validate the latest urgency prediction."""

    donor = validate_matching_donor(donation)

    user = db.session.get(User, donor.user_id)

    try:
        prediction = get_latest_urgency_prediction(
            user,
            donation.id,
        )

    except NotFoundError as exc:
        raise ConflictError("Urgency prediction is required before matching.") from exc

    validate_matching_urgency(prediction)

    return prediction


def resolve_matching_context(
    donation_id: UUID,
) -> dict:
    """Resolve the validated input for NGO matching."""

    donation = resolve_matching_donation(donation_id)

    prediction = resolve_matching_urgency(donation)

    validate_matching_donation(donation)

    validate_current_food_eligibility(donation)

    return {
        "donation": donation,
        "urgency_prediction": prediction,
    }


def validate_current_food_eligibility(
    donation: Donation,
) -> None:
    """Recheck current food eligibility without persistence."""

    now = datetime.now(UTC)

    try:
        predictor = get_urgency_predictor()

    except Exception as exc:
        raise ServiceUnavailableError("Urgency model is unavailable.") from exc

    if predictor.version != URGENCY_MODEL_VERSION:
        raise ConflictError("Unsupported current urgency model version.")

    for item in donation.items:
        features = extract_urgency_features(
            donation,
            item,
            now=now,
        )

        try:
            result = predictor.predict(features)

        except Exception as exc:
            raise ServiceUnavailableError(
                "Current food eligibility check failed."
            ) from exc

        if result["eligibility_status"] != "ELIGIBLE":
            raise ConflictError(
                "Food item is no longer eligible for matching.",
                details={
                    "donation_item_id": str(item.id),
                    "eligibility_status": result["eligibility_status"],
                    "reason": result.get("reason"),
                },
            )


def discover_matching_candidates(
    donation_id: UUID,
    *,
    radius_km: float = DEFAULT_SEARCH_RADIUS_KM,
    candidate_limit: int = DEFAULT_CANDIDATE_LIMIT,
) -> dict:
    """Discover nearby operational NGOs for an eligible donation."""

    radius_km = validate_search_radius(radius_km)

    candidate_limit = validate_candidate_limit(candidate_limit)

    context = resolve_matching_context(donation_id)

    donation = context["donation"]

    candidates = find_nearby_ngos_for_donation(
        donation.id,
        radius_km=radius_km,
        candidate_limit=candidate_limit,
    )

    return {
        **context,
        "search_radius_km": radius_km,
        "candidate_limit": candidate_limit,
        "candidate_count": len(candidates),
        "candidates": candidates,
    }


def calculate_food_compatibility(
    donation: Donation,
    accepted_food_categories: list[str],
) -> dict:
    """Calculate compatible donation items for an NGO."""

    if not isinstance(accepted_food_categories, list):
        raise ConflictError("Invalid NGO accepted food categories.")

    if any(
        not isinstance(category, str) or category not in SUPPORTED_FOOD_CATEGORIES
        for category in accepted_food_categories
    ):
        raise ConflictError("Unsupported NGO food category.")

    accepted_categories = set(accepted_food_categories)

    compatible_items = []
    incompatible_items = []

    total_meals = 0
    compatible_meals = 0

    total_quantity = Decimal("0.00")
    compatible_quantity = Decimal("0.00")

    for item in donation.items:
        if item.food_category not in SUPPORTED_FOOD_CATEGORIES:
            raise ConflictError("Unsupported donation food category.")

        quantity = Decimal(item.quantity_kg)

        total_meals += item.meal_count
        total_quantity += quantity

        item_data = {
            "donation_item_id": str(item.id),
            "food_type": item.food_type,
            "food_category": item.food_category,
            "meal_count": item.meal_count,
            "quantity_kg": format(quantity, ".2f"),
        }

        if item.food_category in accepted_categories:
            compatible_items.append(item_data)

            compatible_meals += item.meal_count
            compatible_quantity += quantity

        else:
            incompatible_items.append(item_data)

    if total_meals <= 0:
        raise ConflictError("Donation has no available meals.")

    compatibility_ratio = compatible_meals / total_meals

    return {
        "total_items": len(donation.items),
        "total_meals": total_meals,
        "total_quantity_kg": format(total_quantity, ".2f"),
        "compatible_item_count": len(compatible_items),
        "compatible_meals": compatible_meals,
        "compatible_quantity_kg": format(compatible_quantity, ".2f"),
        "incompatible_item_count": len(incompatible_items),
        "incompatible_meals": (total_meals - compatible_meals),
        "incompatible_quantity_kg": format(
            total_quantity - compatible_quantity,
            ".2f",
        ),
        "compatibility_ratio": round(compatibility_ratio, 6),
        "fully_compatible": (len(incompatible_items) == 0),
        "is_compatible": compatible_meals > 0,
        "compatible_items": compatible_items,
        "incompatible_items": incompatible_items,
    }


def filter_compatible_candidates(
    context: dict,
) -> dict:
    """Retain NGOs that accept at least one donation item."""

    donation = context["donation"]

    compatible_candidates = []
    incompatible_candidates = []

    for candidate in context["candidates"]:
        compatibility = calculate_food_compatibility(
            donation,
            candidate["accepted_food_categories"],
        )

        enriched_candidate = {
            **candidate,
            "compatibility": compatibility,
        }

        if compatibility["is_compatible"]:
            compatible_candidates.append(enriched_candidate)

        else:
            incompatible_candidates.append(
                {
                    **enriched_candidate,
                    "exclusion_reason": ("NO_COMPATIBLE_FOOD_CATEGORIES"),
                }
            )

    return {
        **context,
        "discovered_candidate_count": len(context["candidates"]),
        "candidate_count": len(compatible_candidates),
        "incompatible_candidate_count": len(incompatible_candidates),
        "candidates": compatible_candidates,
        "incompatible_candidates": (incompatible_candidates),
    }


def discover_compatible_candidates(
    donation_id: UUID,
    *,
    radius_km: float = DEFAULT_SEARCH_RADIUS_KM,
    candidate_limit: int = DEFAULT_CANDIDATE_LIMIT,
) -> dict:
    """Discover nearby NGOs with compatible food categories."""

    context = discover_matching_candidates(
        donation_id,
        radius_km=radius_km,
        candidate_limit=candidate_limit,
    )

    return filter_compatible_candidates(context)


def calculate_allocatable_meals(
    compatible_meals: int,
    effective_demand_meals: int,
) -> int:
    """Calculate maximum potentially allocatable meals."""

    values = {
        "compatible_meals": compatible_meals,
        "effective_demand_meals": effective_demand_meals,
    }

    for field, value in values.items():
        if type(value) is not int or value < 0:
            raise ValidationError(f"{field} must be a non-negative integer.")

    return min(
        compatible_meals,
        effective_demand_meals,
    )


def filter_demand_candidates(
    context: dict,
) -> dict:
    """Retain compatible NGOs with unmet demand and capacity."""

    eligible_candidates = []
    demand_excluded_candidates = []

    as_of = datetime.now(UTC)

    for candidate in context["candidates"]:
        ngo_id = UUID(candidate["ngo_id"])

        demand = resolve_effective_demand(
            ngo_id,
            as_of=as_of,
        )

        compatibility = candidate["compatibility"]

        compatible_meals = compatibility["compatible_meals"]

        effective_demand = demand["effective_demand_meals"]

        allocatable_meals = calculate_allocatable_meals(
            compatible_meals,
            effective_demand,
        )

        enriched_candidate = {
            **candidate,
            "daily_capacity_meals": demand["daily_capacity_meals"],
            "current_beneficiaries": demand["current_beneficiaries"],
            "demand": demand,
            "allocatable_meals": allocatable_meals,
        }

        if allocatable_meals > 0:
            eligible_candidates.append(enriched_candidate)

        else:
            if (
                demand["remaining_capacity_meals"] == 0
                and demand["unmet_demand_after_reservations"] == 0
            ):
                reason = "DEMAND_SATISFIED_AND_CAPACITY_FULL"

            elif demand["remaining_capacity_meals"] == 0:
                reason = "NO_REMAINING_CAPACITY"

            elif demand["unmet_demand_after_reservations"] == 0:
                reason = "DEMAND_ALREADY_SATISFIED"

            else:
                reason = "NO_ALLOCATABLE_MEALS"

            demand_excluded_candidates.append(
                {
                    **enriched_candidate,
                    "exclusion_reason": reason,
                }
            )

    return {
        **context,
        "demand_evaluated_at": as_of.isoformat(),
        "compatible_candidate_count": len(context["candidates"]),
        "candidate_count": len(eligible_candidates),
        "demand_excluded_candidate_count": len(demand_excluded_candidates),
        "candidates": eligible_candidates,
        "demand_excluded_candidates": (demand_excluded_candidates),
    }


def discover_eligible_candidates(
    donation_id: UUID,
    *,
    radius_km: float = DEFAULT_SEARCH_RADIUS_KM,
    candidate_limit: int = DEFAULT_CANDIDATE_LIMIT,
) -> dict:
    """Discover nearby, compatible NGOs with effective demand."""

    context = discover_compatible_candidates(
        donation_id,
        radius_km=radius_km,
        candidate_limit=candidate_limit,
    )

    return filter_demand_candidates(context)


def calculate_matching_score(
    total_meals: int,
    compatible_meals: int,
    effective_demand_meals: int,
    distance_km: float,
    radius_km: float,
) -> dict:
    """Calculate normalized NGO matching scores."""

    meal_values = {
        "total_meals": total_meals,
        "compatible_meals": compatible_meals,
        "effective_demand_meals": effective_demand_meals,
    }

    for field, value in meal_values.items():
        if type(value) is not int or value < 0:
            raise ValidationError(f"{field} must be a non-negative integer.")

    if total_meals == 0:
        raise ValidationError("Total donation meals must be positive.")

    if compatible_meals > total_meals:
        raise ValidationError("Compatible meals cannot exceed total meals.")

    if type(radius_km) not in (int, float):
        raise ValidationError("Search radius must be numeric.")

    if not 0 < radius_km <= 100 or not isfinite(radius_km):
        raise ValidationError("Search radius must be between 0 and 100 km.")

    if type(distance_km) not in (int, float):
        raise ValidationError("Distance must be numeric.")

    if not 0 <= distance_km <= radius_km or not isfinite(distance_km):
        raise ValidationError("Distance must be within the search radius.")

    demand_score = min(
        effective_demand_meals / total_meals,
        1.0,
    )

    proximity_score = max(
        0.0,
        1.0 - distance_km / radius_km,
    )

    compatibility_score = compatible_meals / total_meals

    demand_contribution = DEMAND_WEIGHT * demand_score

    proximity_contribution = PROXIMITY_WEIGHT * proximity_score

    compatibility_contribution = COMPATIBILITY_WEIGHT * compatibility_score

    matching_score = (
        demand_contribution + proximity_contribution + compatibility_contribution
    )

    return {
        "algorithm_version": MATCHING_ALGORITHM_VERSION,
        "demand_score": round(demand_score, 6),
        "proximity_score": round(proximity_score, 6),
        "compatibility_score": round(compatibility_score, 6),
        "demand_contribution": round(demand_contribution, 6),
        "proximity_contribution": round(proximity_contribution, 6),
        "compatibility_contribution": round(compatibility_contribution, 6),
        "matching_score": round(
            min(max(matching_score, 0.0), 1.0),
            6,
        ),
        "weights": {
            "demand": DEMAND_WEIGHT,
            "proximity": PROXIMITY_WEIGHT,
            "compatibility": COMPATIBILITY_WEIGHT,
        },
    }


def score_eligible_candidates(
    context: dict,
    *,
    radius_km: float = DEFAULT_SEARCH_RADIUS_KM,
) -> dict:
    """Calculate scores for eligible NGO candidates."""

    scored_candidates = []

    for candidate in context["candidates"]:
        compatibility = candidate["compatibility"]
        demand = candidate["demand"]

        if candidate["allocatable_meals"] <= 0:
            raise ConflictError("Cannot score an ineligible NGO candidate.")

        score = calculate_matching_score(
            total_meals=compatibility["total_meals"],
            compatible_meals=compatibility["compatible_meals"],
            effective_demand_meals=demand["effective_demand_meals"],
            distance_km=candidate["distance_km"],
            radius_km=radius_km,
        )

        scored_candidates.append(
            {
                **candidate,
                "matching_score": score["matching_score"],
                "score_breakdown": score,
            }
        )

    return {
        **context,
        "matching_algorithm": (MATCHING_ALGORITHM_VERSION),
        "matching_weights": {
            "demand": DEMAND_WEIGHT,
            "proximity": PROXIMITY_WEIGHT,
            "compatibility": COMPATIBILITY_WEIGHT,
        },
        "scored_candidate_count": len(scored_candidates),
        "candidates": scored_candidates,
    }


def discover_scored_candidates(
    donation_id: UUID,
    *,
    radius_km: float = DEFAULT_SEARCH_RADIUS_KM,
    candidate_limit: int = DEFAULT_CANDIDATE_LIMIT,
) -> dict:
    """Discover and score eligible NGO candidates."""

    context = discover_eligible_candidates(
        donation_id,
        radius_km=radius_km,
        candidate_limit=candidate_limit,
    )

    return score_eligible_candidates(
        context,
        radius_km=radius_km,
    )


def rank_scored_candidates(context: dict) -> dict:
    """Rank potential allocations without changing the scored context."""

    candidates = sorted(
        context["candidates"],
        key=lambda candidate: (
            -candidate["matching_score"],
            candidate["distance_km"],
            candidate["ngo_id"],
        ),
    )

    ranked_candidates = [
        {**candidate, "rank": rank}
        for rank, candidate in enumerate(candidates, start=1)
    ]

    return {
        **context,
        "eligible_candidate_count": len(candidates),
        "ranked_candidate_count": len(ranked_candidates),
        "candidates": ranked_candidates,
    }


def discover_ranked_candidates(
    donation_id: UUID,
    *,
    radius_km: float = DEFAULT_SEARCH_RADIUS_KM,
    candidate_limit: int = DEFAULT_CANDIDATE_LIMIT,
) -> dict:
    """Discover and rank NGOs while retaining the internal donation object."""

    context = discover_scored_candidates(
        donation_id,
        radius_km=radius_km,
        candidate_limit=candidate_limit,
    )

    return rank_scored_candidates(context)


def build_matching_response(context: dict) -> dict:
    """Serialize a ranked context without exposing the donation ORM object."""

    donation = context["donation"]
    prediction = context["urgency_prediction"]
    summary = prediction["summary"]
    candidates = [dict(candidate) for candidate in context["candidates"]]

    best_candidate = None

    if candidates:
        best = candidates[0]
        best_candidate = {
            "ngo_id": best["ngo_id"],
            "organization_name": best["organization_name"],
            "rank": best["rank"],
            "distance_km": best["distance_km"],
            "matching_score": best["matching_score"],
            "allocatable_meals": best["allocatable_meals"],
        }

    total_quantity = sum(
        (item.quantity_kg for item in donation.items),
        Decimal("0.00"),
    )

    return {
        "donation": {
            "id": str(donation.id),
            "status": donation.status,
            "pickup_deadline": donation.pickup_deadline.isoformat(),
            "total_items": len(donation.items),
            "total_meals": sum(item.meal_count for item in donation.items),
            "total_quantity_kg": float(total_quantity),
        },
        "urgency": {
            "eligibility_status": summary["eligibility_status"],
            "urgency_level": summary["urgency_level"],
            "model_version": prediction["model_version"],
            "predicted_at": prediction["predicted_at"],
        },
        "matching_algorithm": context["matching_algorithm"],
        "matching_weights": dict(context["matching_weights"]),
        "search_radius_km": context["search_radius_km"],
        "candidate_limit": context["candidate_limit"],
        "demand_evaluated_at": context["demand_evaluated_at"],
        "discovered_candidate_count": context["discovered_candidate_count"],
        "compatible_candidate_count": context["compatible_candidate_count"],
        "incompatible_candidate_count": context["incompatible_candidate_count"],
        "demand_excluded_candidate_count": context["demand_excluded_candidate_count"],
        "eligible_candidate_count": context["eligible_candidate_count"],
        "ranked_candidate_count": context["ranked_candidate_count"],
        "candidates": candidates,
        "best_candidate": best_candidate,
        "incompatible_candidates": [
            dict(candidate) for candidate in context["incompatible_candidates"]
        ],
        "demand_excluded_candidates": [
            dict(candidate) for candidate in context["demand_excluded_candidates"]
        ],
    }


def match_donation(
    donation_id: UUID,
    *,
    radius_km: float = DEFAULT_SEARCH_RADIUS_KM,
    candidate_limit: int = DEFAULT_CANDIDATE_LIMIT,
) -> dict:
    """Return ranked potential allocations without reserving or persisting them."""

    context = discover_ranked_candidates(
        donation_id,
        radius_km=radius_km,
        candidate_limit=candidate_limit,
    )

    return build_matching_response(context)
