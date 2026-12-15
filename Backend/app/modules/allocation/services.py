"""Read-only supply accounting and foundations for transactional allocation.

Reuse ranked matching, effective demand and donation lifecycle validation.
Initial reservations must use AllocationStatus.PENDING and must not add inventory.
Supply is arithmetic only: expiry, eligibility and authorization are not checked.
Plans are computational only; reservation persistence and lifecycle changes are
not implemented here.
"""

from copy import deepcopy
from datetime import UTC, datetime
from decimal import ROUND_DOWN, Decimal, InvalidOperation, localcontext
from math import isfinite
from uuid import UUID

from sqlalchemy import func, or_, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import selectinload

from app.core.exceptions import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ServiceUnavailableError,
    ValidationError,
)
from app.extensions import db
from app.models import (
    Allocation,
    AllocationItem,
    AllocationStatus,
    Donation,
    DonationItem,
    DonationStatus,
    DonorProfile,
    NGOProfile,
    User,
    UserRole,
)
from app.modules.allocation import matching
from app.modules.allocation.demand import resolve_effective_demand
from app.modules.allocation.geospatial import (
    DEFAULT_CANDIDATE_LIMIT,
    DEFAULT_SEARCH_RADIUS_KM,
    find_nearby_ngos_for_donation,
    validate_candidate_limit,
    validate_search_radius,
)
from app.modules.allocation.matching import SUPPORTED_FOOD_CATEGORIES
from app.modules.donations.lifecycle import (
    can_transition,
    is_donation_expired,
    transition_donation,
)
from app.modules.notifications.donation_events import transition_with_notification
from app.modules.notifications.services import create_notification, create_notifications

# AllocationItem and DonationItem quantities use Numeric(10, 2).
QUANTITY_QUANTUM = Decimal("0.01")
MAX_QUANTITY_KG = Decimal("99999999.99")


def plan_donation_allocation(supply: dict, candidates: list[dict]) -> dict:
    """Greedily distribute one supply snapshot in existing NGO rank order."""
    if not isinstance(supply, dict) or not isinstance(candidates, list):
        raise ValidationError("Supply and ranked candidates are required.")
    identities = set()
    ranks = set()
    try:
        for candidate in candidates:
            identity = UUID(str(candidate["ngo_id"]))
            rank = candidate["rank"]
            if identity in identities:
                raise ConflictError("Duplicate NGO in allocation candidates.")
            if type(rank) is not int or rank < 1 or rank in ranks:
                raise ValidationError(
                    "Candidate ranks must be distinct positive integers."
                )
            identities.add(identity)
            ranks.add(rank)
        updated = deepcopy(supply)
        for item in updated["items"]:
            item.setdefault("planned_meals", 0)
            item.setdefault("planned_quantity_kg", Decimal("0.00"))
        totals = _planned_supply_totals(updated["items"])
        if any(key in supply and supply[key] != value for key, value in totals.items()):
            raise ConflictError("Supply totals disagree with item-level accounting.")
        updated.update(totals)
    except (KeyError, ValueError, TypeError) as exc:
        raise ValidationError("Malformed allocation planning inputs.") from exc

    plans = []
    for candidate in sorted(candidates, key=lambda row: row["rank"]):
        if updated["usable_remaining_item_count"] == 0:
            break
        plan = plan_ngo_allocation(updated, candidate)
        updated = plan.pop("updated_supply")
        if plan["planned_item_count"]:
            plans.append(plan)
    return {
        "donation_id": str(supply["donation_id"]),
        "plans": plans,
        "allocated_ngo_count": len(plans),
        "planned_meals": sum(plan["planned_meals"] for plan in plans),
        "planned_quantity_kg": sum(
            (plan["planned_quantity_kg"] for plan in plans), Decimal("0.00")
        ),
        "remaining_meals": updated["remaining_meals"],
        "remaining_quantity_kg": updated["remaining_quantity_kg"],
        "updated_supply": updated,
        "persisted": False,
    }


def calculate_allocation_quantity(
    remaining_meals: int,
    remaining_quantity_kg: Decimal,
    requested_meals: int,
) -> Decimal:
    """Round partial slices down; give the final slice the exact remainder."""
    if type(remaining_meals) is not int or remaining_meals < 0:
        raise ValidationError("Remaining meals must be a non-negative integer.")
    if type(requested_meals) is not int or requested_meals < 0:
        raise ValidationError("Requested meals must be a non-negative integer.")
    quantity = _validate_supply_quantity(remaining_quantity_kg, "Remaining quantity")
    if requested_meals > remaining_meals:
        raise ConflictError("Requested meals exceed remaining meals.")
    if requested_meals == 0:
        return Decimal("0.00")
    if remaining_meals == 0 or quantity == 0:
        raise ConflictError("Positive allocation requires usable remaining supply.")
    if requested_meals == remaining_meals:
        return quantity

    # Keep multiplication exact even for large integer inputs, and do not change
    # the caller's Decimal context. No binary floating-point arithmetic is used.
    with localcontext() as context:
        context.prec = max(context.prec, len(str(remaining_meals)) + 12)
        context.rounding = ROUND_DOWN
        return (quantity * requested_meals / remaining_meals).quantize(
            QUANTITY_QUANTUM, rounding=ROUND_DOWN
        )


def _planned_supply_totals(items: list[dict]) -> dict:
    """Summarize persisted reservations, computational plans and remainders."""
    totals = {
        f"{prefix}_{unit}": sum(
            (item[f"{prefix}_{unit}"] for item in items),
            Decimal("0.00") if unit == "quantity_kg" else 0,
        )
        for prefix in ("original", "allocated", "planned", "remaining")
        for unit in ("meals", "quantity_kg")
    }
    return {
        **totals,
        "total_items": len(items),
        "usable_remaining_item_count": sum(
            item["has_usable_remaining_supply"] for item in items
        ),
        "has_residual_inconsistency": any(
            item["has_residual_inconsistency"] for item in items
        ),
    }


def plan_ngo_allocation(supply: dict, candidate: dict) -> dict:
    """Plan for one NGO without persistence, expiry checks or input mutation.

    Matching compatibility must describe the same original food items. Existing
    allocated_* values remain persisted-only; planned_* values accumulate across
    computational slices so updated_supply can be passed to another NGO planner.
    Transactional callers must revalidate eligibility and budgets under locks.
    """
    if not isinstance(supply, dict) or not isinstance(candidate, dict):
        raise ValidationError("Supply and candidate must be dictionaries.")

    try:
        donation_id = UUID(str(supply["donation_id"]))
        ngo_id = UUID(str(candidate["ngo_id"]))
        rank = candidate["rank"]
        score = candidate["matching_score"]
        distance = candidate["distance_km"]
        demand = candidate["demand"]["effective_demand_meals"]
        limit = candidate["allocatable_meals"]
        categories = candidate["accepted_food_categories"]
        compatible_items = candidate["compatibility"]["compatible_items"]
        if type(rank) is not int or rank < 1:
            raise ValidationError("NGO rank must be a positive integer.")
        if (
            type(score) not in (int, float)
            or not 0 <= score <= 1
            or not isfinite(score)
        ):
            raise ValidationError("Matching score must be finite and between 0 and 1.")
        if (
            type(distance) not in (int, float)
            or not 0 <= distance <= 20100
            or not isfinite(distance)
        ):
            raise ValidationError("Geographical distance must be finite and valid.")
        if any(type(value) is not int or value < 0 for value in (demand, limit)):
            raise ValidationError(
                "Effective demand and allocation limit must be non-negative integers."
            )
        if not isinstance(categories, list) or any(
            not isinstance(category, str) or category not in SUPPORTED_FOOD_CATEGORIES
            for category in categories
        ):
            raise ValidationError("Invalid accepted food categories.")
        if not isinstance(compatible_items, list) or not isinstance(
            supply["items"], list
        ):
            raise ValidationError("Supply and compatibility items must be lists.")

        updated_supply = deepcopy(supply)
        items_by_id = {}
        order = {}
        for item in updated_supply["items"]:
            item_id = UUID(str(item["donation_item_id"]))
            if item_id in items_by_id:
                raise ConflictError("Duplicate donation item in supply.")
            expiry = datetime.fromisoformat(item["usable_until"])
            if expiry.tzinfo is None or expiry.utcoffset() is None:
                raise ValidationError("Item expiry must be timezone-aware.")
            if not isinstance(item["food_type"], str) or not item["food_type"]:
                raise ValidationError("Item food type is required.")
            if item["food_category"] not in SUPPORTED_FOOD_CATEGORIES:
                raise ValidationError("Invalid item food category.")
            persisted = calculate_remaining_item_supply(
                item["original_meals"],
                item["original_quantity_kg"],
                item["allocated_meals"],
                item["allocated_quantity_kg"],
            )
            planned_meals = item.get("planned_meals", 0)
            planned_quantity = _validate_supply_quantity(
                item.get("planned_quantity_kg", Decimal("0.00")), "Planned quantity"
            )
            if type(planned_meals) is not int or planned_meals < 0:
                raise ValidationError("Planned meals must be a non-negative integer.")
            if (planned_meals == 0) != (planned_quantity == 0):
                raise ConflictError(
                    "Existing planned meals and quantity are inconsistent."
                )
            accounted = calculate_remaining_item_supply(
                persisted["original_meals"],
                persisted["original_quantity_kg"],
                persisted["allocated_meals"] + planned_meals,
                persisted["allocated_quantity_kg"] + planned_quantity,
            )
            if (
                type(item["remaining_meals"]) is not int
                or item["remaining_meals"] != accounted["remaining_meals"]
                or _validate_supply_quantity(
                    item["remaining_quantity_kg"], "Remaining quantity"
                )
                != accounted["remaining_quantity_kg"]
            ):
                raise ConflictError(
                    "Item remainder disagrees with persisted and planned accounting."
                )
            item.update(
                {
                    **accounted,
                    "donation_item_id": str(item_id),
                    "allocated_meals": persisted["allocated_meals"],
                    "allocated_quantity_kg": persisted["allocated_quantity_kg"],
                    "planned_meals": planned_meals,
                    "planned_quantity_kg": planned_quantity,
                }
            )
            items_by_id[item_id] = item
            order[item_id] = expiry

        compatible_ids = set()
        for compatible in compatible_items:
            item_id = UUID(str(compatible["donation_item_id"]))
            if item_id in compatible_ids or item_id not in items_by_id:
                raise ConflictError(
                    "Matching compatibility contains duplicate or unknown item IDs."
                )
            item = items_by_id[item_id]
            if (
                compatible["food_category"] != item["food_category"]
                or compatible["food_type"] != item["food_type"]
                or item["food_category"] not in categories
            ):
                raise ConflictError(
                    "Matching compatibility disagrees with donation item identity."
                )
            compatible_ids.add(item_id)
        if any(
            (item["food_category"] in categories) != (item_id in compatible_ids)
            for item_id, item in items_by_id.items()
        ):
            raise ConflictError(
                "Matching compatible item IDs disagree with accepted categories."
            )

        initial_totals = _planned_supply_totals(updated_supply["items"])
        if any(
            key in supply and supply[key] != value
            for key, value in initial_totals.items()
        ):
            raise ConflictError("Supply totals disagree with item-level accounting.")
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise ValidationError(
            "Missing or malformed supply or candidate fields."
        ) from exc

    items = sorted(
        items_by_id.values(),
        key=lambda item: (
            order[UUID(item["donation_item_id"])],
            UUID(item["donation_item_id"]),
        ),
    )
    budget = min(demand, limit)
    remaining_budget = budget
    planned_items = []
    for item in items:
        if remaining_budget == 0:
            break
        if (
            UUID(item["donation_item_id"]) not in compatible_ids
            or not item["has_usable_remaining_supply"]
        ):
            continue
        meals = min(item["remaining_meals"], remaining_budget)
        quantity = calculate_allocation_quantity(
            item["remaining_meals"], item["remaining_quantity_kg"], meals
        )
        if quantity == 0:
            continue
        planned_items.append(
            {
                "donation_item_id": item["donation_item_id"],
                "food_type": item["food_type"],
                "food_category": item["food_category"],
                "usable_until": item["usable_until"],
                "allocated_meals": meals,
                "allocated_quantity_kg": quantity,
            }
        )
        item["planned_meals"] += meals
        item["planned_quantity_kg"] += quantity
        item["remaining_meals"] -= meals
        item["remaining_quantity_kg"] -= quantity
        item["has_usable_remaining_supply"] = (
            item["remaining_meals"] > 0 and item["remaining_quantity_kg"] > 0
        )
        item["has_residual_inconsistency"] = (item["remaining_meals"] == 0) != (
            item["remaining_quantity_kg"] == 0
        )
        remaining_budget -= meals

    updated_supply.update(_planned_supply_totals(items))
    updated_supply["items"] = items
    planned_meals = budget - remaining_budget
    return {
        "donation_id": str(donation_id),
        "ngo_id": str(ngo_id),
        "rank": rank,
        "matching_score": score,
        "distance_km": distance,
        "initial_effective_demand_meals": demand,
        "initial_allocation_budget_meals": budget,
        "planned_meals": planned_meals,
        "planned_quantity_kg": sum(
            (item["allocated_quantity_kg"] for item in planned_items), Decimal("0.00")
        ),
        "remaining_effective_demand_meals": demand - planned_meals,
        "remaining_allocation_budget_meals": remaining_budget,
        "planned_item_count": len(planned_items),
        "items": planned_items,
        "updated_supply": updated_supply,
        "persisted": False,
    }


def _validate_supply_quantity(value, field_name: str) -> Decimal:
    """Accept finite cent-kilogram quantities without silently rounding input."""
    if type(value) not in (Decimal, int, float, str):
        raise ValidationError(f"{field_name} must be a valid decimal quantity.")

    try:
        quantity = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise ValidationError(
            f"{field_name} must be a valid decimal quantity."
        ) from None

    if not quantity.is_finite():
        raise ValidationError(f"{field_name} must be finite.")

    if quantity < 0 or quantity > MAX_QUANTITY_KG:
        raise ValidationError(f"{field_name} must be between 0 and 99999999.99.")

    rounded = quantity.quantize(QUANTITY_QUANTUM)
    if quantity != rounded:
        raise ValidationError(f"{field_name} must have at most two decimal places.")

    return rounded


def calculate_remaining_item_supply(
    original_meals: int,
    original_quantity_kg: Decimal | float | str,
    allocated_meals: int,
    allocated_quantity_kg: Decimal | float | str,
) -> dict:
    """Calculate arithmetic remainders; retain unusable one-sided residuals."""
    if type(original_meals) is not int or original_meals <= 0:
        raise ValidationError("Original meals must be a positive integer.")
    if type(allocated_meals) is not int or allocated_meals < 0:
        raise ValidationError("Allocated meals must be a non-negative integer.")

    original_quantity = _validate_supply_quantity(
        original_quantity_kg, "Original quantity"
    )
    allocated_quantity = _validate_supply_quantity(
        allocated_quantity_kg, "Allocated quantity"
    )
    if original_quantity == 0:
        raise ValidationError("Original quantity must be positive.")

    if allocated_meals > original_meals:
        raise ConflictError("Allocated meals exceed original item meals.")
    if allocated_quantity > original_quantity:
        raise ConflictError("Allocated quantity exceeds original item quantity.")

    remaining_meals = original_meals - allocated_meals
    remaining_quantity = original_quantity - allocated_quantity

    return {
        "original_meals": original_meals,
        "original_quantity_kg": original_quantity,
        "allocated_meals": allocated_meals,
        "allocated_quantity_kg": allocated_quantity,
        "remaining_meals": remaining_meals,
        "remaining_quantity_kg": remaining_quantity,
        "has_usable_remaining_supply": remaining_meals > 0 and remaining_quantity > 0,
        "has_residual_inconsistency": (remaining_meals == 0)
        != (remaining_quantity == 0),
    }


def resolve_remaining_donation_supply(donation_id: UUID) -> dict:
    """Account for persisted allocations of every status, without authorizing food.

    Quantities remain Decimal. Arithmetic availability does not establish expiry
    or urgency eligibility. Callers must flush their own changes explicitly;
    this inspection never autoflushes, locks, commits or invokes matching.
    """
    with db.session.no_autoflush:
        donation = db.session.execute(
            select(Donation.id, Donation.status).where(Donation.id == donation_id)
        ).one_or_none()
        if donation is None:
            raise NotFoundError("Donation not found.")

        items = db.session.execute(
            select(
                DonationItem.id,
                DonationItem.food_type,
                DonationItem.food_category,
                DonationItem.usable_until,
                DonationItem.meal_count,
                DonationItem.quantity_kg,
            )
            .where(DonationItem.donation_id == donation_id)
            .order_by(DonationItem.usable_until.asc(), DonationItem.id.asc())
        ).all()

        # Both directions matter: an allocation may point to another donation's
        # item, or another donation's allocation may point to one of our items.
        allocations = db.session.execute(
            select(
                AllocationItem.donation_item_id,
                Allocation.donation_id.label("allocation_donation_id"),
                DonationItem.donation_id.label("item_donation_id"),
                func.sum(AllocationItem.allocated_meals).label("meals"),
                func.sum(AllocationItem.allocated_quantity_kg).label("quantity_kg"),
            )
            .select_from(AllocationItem)
            .join(Allocation, Allocation.id == AllocationItem.allocation_id)
            .join(DonationItem, DonationItem.id == AllocationItem.donation_item_id)
            .where(
                or_(
                    Allocation.donation_id == donation_id,
                    DonationItem.donation_id == donation_id,
                )
            )
            .group_by(
                AllocationItem.donation_item_id,
                Allocation.donation_id,
                DonationItem.donation_id,
            )
        ).all()

        allocated_by_item = {}
        for allocation in allocations:
            if allocation.allocation_donation_id != allocation.item_donation_id:
                raise ConflictError(
                    "Allocation item does not belong to its parent allocation's donation.",
                    details={"donation_item_id": str(allocation.donation_item_id)},
                )
            allocated_by_item[allocation.donation_item_id] = (
                allocation.meals,
                allocation.quantity_kg,
            )

        result_items = []
        for item in items:
            meals, quantity = allocated_by_item.get(item.id, (0, Decimal("0.00")))
            try:
                supply = calculate_remaining_item_supply(
                    item.meal_count, item.quantity_kg, meals, quantity
                )
            except (ValidationError, ConflictError) as exc:
                raise ConflictError(
                    "Invalid persisted donation item supply.",
                    details={"donation_item_id": str(item.id), "reason": exc.message},
                ) from exc
            result_items.append(
                {
                    "donation_item_id": str(item.id),
                    "food_type": item.food_type,
                    "food_category": item.food_category,
                    "usable_until": item.usable_until.isoformat(),
                    **supply,
                }
            )

        totals = {
            key: sum(
                (item[key] for item in result_items),
                Decimal("0.00") if key.endswith("_kg") else 0,
            )
            for key in (
                "original_meals",
                "original_quantity_kg",
                "allocated_meals",
                "allocated_quantity_kg",
                "remaining_meals",
                "remaining_quantity_kg",
            )
        }
        return {
            "donation_id": str(donation.id),
            "donation_status": donation.status,
            "total_items": len(result_items),
            **totals,
            "usable_remaining_item_count": sum(
                item["has_usable_remaining_supply"] for item in result_items
            ),
            "has_residual_inconsistency": any(
                item["has_residual_inconsistency"] for item in result_items
            ),
            "eligibility_checked": False,
            "items": result_items,
        }


def _allocation_scope(user: User):
    """Refresh account/profile authorization; JWT claims never grant ownership."""
    current = db.session.scalar(
        select(User).where(User.id == user.id).execution_options(populate_existing=True)
    )
    if current is None or not current.is_active:
        raise ForbiddenError("User account is not active.")
    if current.role == UserRole.ADMIN.value:
        return current, None
    model = {UserRole.DONOR.value: DonorProfile, UserRole.NGO.value: NGOProfile}.get(
        current.role
    )
    if model is None:
        raise ForbiddenError("You do not have allocation access.")
    profile = db.session.scalar(
        select(model)
        .where(model.user_id == current.id)
        .execution_options(populate_existing=True)
    )
    if (
        profile is None
        or not profile.is_verified
        or (isinstance(profile, NGOProfile) and not profile.is_active)
    ):
        raise ForbiddenError("An active, verified profile is required.")
    return current, profile


def _require_donation_access(user: User, donation: Donation, *, initiate=False):
    current, profile = _allocation_scope(user)
    if initiate and current.role != UserRole.DONOR.value:
        raise ForbiddenError("Only the owning donor can initiate allocation.")
    if current.role == UserRole.DONOR.value and profile.id != donation.donor_id:
        raise NotFoundError("Donation not found.")
    if current.role == UserRole.NGO.value:
        assigned = db.session.scalar(
            select(Allocation.id)
            .where(
                Allocation.donation_id == donation.id, Allocation.ngo_id == profile.id
            )
            .limit(1)
        )
        if assigned is None:
            raise NotFoundError("Donation allocations not found.")
    return current, profile


def _lock_donation_for_allocation(donation_id: UUID) -> Donation:
    """Shared writer order: donation, items, donor, sorted NGOs, sorted users.

    Inventory and forecast writers already lock NGOProfile before stock/forecast
    changes. Reserving and responding use the same parent lock. No writer here
    locks another donation after taking an NGO lock.
    """
    if db.engine.dialect.name != "postgresql":
        raise ServiceUnavailableError("Allocation writes require PostgreSQL/PostGIS.")
    if db.session.connection().get_isolation_level() != "READ COMMITTED":
        raise ServiceUnavailableError(
            "Allocation writes require READ COMMITTED isolation."
        )
    db.session.execute(text("SET LOCAL lock_timeout = '5s'"))
    db.session.execute(text("SET LOCAL statement_timeout = '20s'"))
    donation = db.session.scalar(
        select(Donation)
        .where(Donation.id == donation_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if donation is None:
        raise NotFoundError("Donation not found.")
    db.session.scalars(
        select(DonationItem)
        .where(DonationItem.donation_id == donation_id)
        .order_by(DonationItem.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).all()
    # Refresh the collection without replacing it or generating relationship writes.
    db.session.expire(donation, ["items"])
    list(donation.items)
    donor = db.session.scalar(
        select(DonorProfile)
        .where(DonorProfile.id == donation.donor_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if donor is None:
        raise ConflictError("Donation donor profile is unavailable.")
    return donation


def _lock_recipient_profiles(donation: Donation, ngo_ids, actor: User):
    profiles = db.session.scalars(
        select(NGOProfile)
        .where(NGOProfile.id.in_(ngo_ids))
        .order_by(NGOProfile.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).all()
    donor = db.session.get(DonorProfile, donation.donor_id)
    user_ids = {actor.id, donor.user_id, *(profile.user_id for profile in profiles)}
    db.session.scalars(
        select(User)
        .where(User.id.in_(user_ids))
        .order_by(User.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).all()
    return profiles


def _rollback_allocation(exc):
    db.session.rollback()
    if isinstance(exc, DBAPIError) and getattr(exc.orig, "sqlstate", None) in {
        "55P03",
        "40P01",
        "40001",
        "57014",
    }:
        raise ConflictError(
            "Allocation resources are busy; retry the request."
        ) from exc


def _allocation_payloads(allocations):
    """Serialize a batch with shared lookups, never including user accounts."""
    ngo_ids = {row.ngo_id for row in allocations}
    ngos = {
        row.id: row
        for row in db.session.scalars(
            select(NGOProfile).where(NGOProfile.id.in_(ngo_ids))
        ).all()
    }
    item_ids = {item.donation_item_id for row in allocations for item in row.items}
    food = {
        row.id: row
        for row in db.session.scalars(
            select(DonationItem).where(DonationItem.id.in_(item_ids))
        ).all()
    }
    results = []
    for row in allocations:
        items = []
        for item in sorted(row.items, key=lambda x: x.donation_item_id):
            source = food.get(item.donation_item_id)
            if source is None or source.donation_id != row.donation_id:
                raise ConflictError(
                    "Allocation item does not belong to its parent donation."
                )
            items.append(
                {
                    "donation_item_id": str(source.id),
                    "food_type": source.food_type,
                    "food_category": source.food_category,
                    "usable_until": source.usable_until.isoformat(),
                    "allocated_meals": item.allocated_meals,
                    "allocated_quantity_kg": format(item.allocated_quantity_kg, ".2f"),
                }
            )
        results.append(
            {
                "id": str(row.id),
                "donation_id": str(row.donation_id),
                "ngo_id": str(row.ngo_id),
                "organization_name": ngos[row.ngo_id].organization_name,
                "status": row.status,
                "matching_score": row.matching_score,
                "distance_km": row.distance_km,
                "accepted_at": row.accepted_at.isoformat() if row.accepted_at else None,
                "allocated_meals": sum(item.allocated_meals for item in row.items),
                "allocated_quantity_kg": format(
                    sum(
                        (item.allocated_quantity_kg for item in row.items),
                        Decimal("0.00"),
                    ),
                    ".2f",
                ),
                "items": items,
            }
        )
    return results


def _donation_allocation_statement(donation_id):
    return (
        select(Allocation)
        .options(selectinload(Allocation.items))
        .where(Allocation.donation_id == donation_id)
        .order_by(
            Allocation.matching_score.desc(),
            Allocation.distance_km,
            Allocation.ngo_id,
            Allocation.id,
        )
        .execution_options(populate_existing=True)
    )


def _allocation_batch_response(
    donation, previous, current, allocations, *, context=None, plans=None
):
    newly_meals = current["allocated_meals"] - previous["allocated_meals"]
    newly_quantity = (
        current["allocated_quantity_kg"] - previous["allocated_quantity_kg"]
    )
    outcome = (
        "NO_ALLOCATION"
        if not allocations
        else (
            "FULL"
            if current["remaining_meals"] == 0 and current["remaining_quantity_kg"] == 0
            else "PARTIAL"
        )
    )
    coverage = (
        (
            Decimal(current["allocated_meals"]) * 100 / current["original_meals"]
        ).quantize(QUANTITY_QUANTUM)
        if current["original_meals"]
        else Decimal("0.00")
    )
    payloads = _allocation_payloads(allocations)
    plan_by_ngo = {plan["ngo_id"]: plan for plan in plans or []}
    for payload in payloads:
        plan = plan_by_ngo.get(payload["ngo_id"])
        if plan:
            payload["matching_rank"] = plan["rank"]
            payload["initial_effective_demand_meals"] = plan[
                "initial_effective_demand_meals"
            ]
            payload["initial_allocation_budget_meals"] = plan[
                "initial_allocation_budget_meals"
            ]
    return {
        "donation_id": str(donation.id),
        "donation_status": donation.status,
        "outcome": outcome,
        "original_meals": current["original_meals"],
        "original_quantity_kg": format(current["original_quantity_kg"], ".2f"),
        "previously_allocated_meals": previous["allocated_meals"],
        "previously_allocated_quantity_kg": format(
            previous["allocated_quantity_kg"], ".2f"
        ),
        "newly_allocated_meals": newly_meals,
        "newly_allocated_quantity_kg": format(newly_quantity, ".2f"),
        "remaining_meals": current["remaining_meals"],
        "remaining_quantity_kg": format(current["remaining_quantity_kg"], ".2f"),
        "allocation_coverage_percent": float(coverage),
        "allocated_ngo_count": len({row.ngo_id for row in allocations}),
        "allocations": payloads,
        "matching": {
            key: context[key]
            for key in (
                "matching_algorithm",
                "matching_weights",
                "search_radius_km",
                "candidate_limit",
                "demand_evaluated_at",
                "discovered_candidate_count",
                "ranked_candidate_count",
            )
        }
        if context
        else None,
    }


def allocate_donation(
    user: User,
    donation_id: UUID,
    *,
    radius_km=DEFAULT_SEARCH_RADIUS_KM,
    candidate_limit=DEFAULT_CANDIDATE_LIMIT,
) -> dict:
    """Atomically create one initial PENDING batch, synchronized with stock writers."""
    try:
        radius_km = validate_search_radius(radius_km)
        candidate_limit = validate_candidate_limit(candidate_limit)
        donation = _lock_donation_for_allocation(donation_id)
        _require_donation_access(user, donation, initiate=True)
        matching.validate_matching_donation(donation)
        previous = resolve_remaining_donation_supply(donation.id)
        if (
            db.session.scalar(
                select(Allocation.id)
                .where(Allocation.donation_id == donation.id)
                .limit(1)
            )
            is not None
        ):
            raise ConflictError(
                "Initial allocation already exists; automatic reallocation is not supported."
            )
        nearby = find_nearby_ngos_for_donation(
            donation.id, radius_km=radius_km, candidate_limit=candidate_limit
        )
        locked_ids = {UUID(row["ngo_id"]) for row in nearby}
        _lock_recipient_profiles(donation, locked_ids, user)
        _require_donation_access(user, donation, initiate=True)
        context = matching.discover_ranked_candidates(
            donation.id, radius_km=radius_km, candidate_limit=candidate_limit
        )
        discovered_ids = {
            UUID(row["ngo_id"])
            for key in (
                "candidates",
                "incompatible_candidates",
                "demand_excluded_candidates",
            )
            for row in context[key]
        }
        if not discovered_ids.issubset(locked_ids):
            raise ConflictError("Matching candidates changed; retry allocation.")
        batch = plan_donation_allocation(previous, context["candidates"])
        matching.validate_matching_donation(donation)
        matching.validate_current_food_eligibility(donation)
        source_ids = {item.id for item in donation.items}
        allocations = []
        for plan in batch["plans"]:
            allocation = Allocation(
                donation_id=donation.id,
                ngo_id=UUID(plan["ngo_id"]),
                status=AllocationStatus.PENDING.value,
                distance_km=plan["distance_km"],
                matching_score=plan["matching_score"],
            )
            for item in plan["items"]:
                if (
                    UUID(item["donation_item_id"]) not in source_ids
                    or type(item["allocated_meals"]) is not int
                    or item["allocated_meals"] <= 0
                    or item["allocated_quantity_kg"] <= 0
                ):
                    raise ConflictError(
                        "Invalid planned allocation item ownership or quantity."
                    )
                allocation.items.append(
                    AllocationItem(
                        donation_item_id=UUID(item["donation_item_id"]),
                        allocated_meals=item["allocated_meals"],
                        allocated_quantity_kg=item["allocated_quantity_kg"],
                    )
                )
            if not allocation.items:
                raise ConflictError("Empty allocation header is not permitted.")
            db.session.add(allocation)
            allocations.append(allocation)
        if allocations:
            transition_donation(donation, DonationStatus.MATCHED)
            transition_donation(donation, DonationStatus.ALLOCATED)
            create_notifications(
                (db.session.get(NGOProfile, row.ngo_id).user_id for row in allocations),
                "ALLOCATION_CREATED",
            )
        db.session.flush()
        current = resolve_remaining_donation_supply(donation.id)
        if (
            current["remaining_meals"] != batch["remaining_meals"]
            or current["remaining_quantity_kg"] != batch["remaining_quantity_kg"]
        ):
            raise ConflictError(
                "Persisted allocation does not conserve planned supply."
            )
        response = _allocation_batch_response(
            donation,
            previous,
            current,
            allocations,
            context=context,
            plans=batch["plans"],
        )
        db.session.commit()
        return response
    except Exception as exc:
        _rollback_allocation(exc)
        raise


def list_allocations(user: User, filters: dict) -> dict:
    current, profile = _allocation_scope(user)
    statement = select(Allocation).options(selectinload(Allocation.items))
    if current.role == UserRole.DONOR.value:
        statement = statement.join(Donation).where(Donation.donor_id == profile.id)
    elif current.role == UserRole.NGO.value:
        statement = statement.where(Allocation.ngo_id == profile.id)
    for key in ("donation_id", "ngo_id", "status"):
        if key in filters:
            statement = statement.where(getattr(Allocation, key) == filters[key])
    pagination = db.paginate(
        statement.order_by(Allocation.created_at.desc(), Allocation.id),
        page=filters.get("page", 1),
        per_page=filters.get("per_page", 20),
        max_per_page=100,
        error_out=False,
    )
    return {
        "allocations": _allocation_payloads(pagination.items),
        "pagination": {
            "page": pagination.page,
            "per_page": pagination.per_page,
            "total": pagination.total,
            "total_pages": pagination.pages,
        },
    }


def get_allocation(user: User, allocation_id: UUID) -> dict:
    current, profile = _allocation_scope(user)
    statement = (
        select(Allocation)
        .options(selectinload(Allocation.items))
        .where(Allocation.id == allocation_id)
    )
    if current.role == UserRole.NGO.value:
        statement = statement.where(Allocation.ngo_id == profile.id)
    elif current.role == UserRole.DONOR.value:
        statement = statement.join(Donation).where(Donation.donor_id == profile.id)
    allocation = db.session.scalar(statement.execution_options(populate_existing=True))
    if allocation is None:
        raise NotFoundError("Allocation not found.")
    donation = db.session.get(Donation, allocation.donation_id)
    return {
        **_allocation_payloads([allocation])[0],
        "donation_status": donation.status,
        "pickup_deadline": donation.pickup_deadline.isoformat(),
    }


def get_donation_allocations(user: User, donation_id: UUID) -> dict:
    donation = db.session.get(Donation, donation_id, populate_existing=True)
    if donation is None:
        raise NotFoundError("Donation not found.")
    current_user, profile = _require_donation_access(user, donation)
    statement = _donation_allocation_statement(donation_id)
    if current_user.role == UserRole.NGO.value:
        allocations = db.session.scalars(
            statement.where(Allocation.ngo_id == profile.id)
        ).all()
        return {
            "donation_id": str(donation.id),
            "donation_status": donation.status,
            "allocations": _allocation_payloads(allocations),
        }
    allocations = db.session.scalars(statement).all()
    current = resolve_remaining_donation_supply(donation_id)
    # A retrieval has no newly created reservations. Historical metadata is not invented.
    return _allocation_batch_response(donation, current, current, allocations)


def respond_to_allocation(user: User, allocation_id: UUID, *, accept: bool) -> dict:
    """Assigned verified NGOs may respond once; source food is never released."""
    try:
        if type(accept) is not bool:
            raise ValidationError("An explicit acceptance decision is required.")
        donation_id = db.session.scalar(
            select(Allocation.donation_id).where(Allocation.id == allocation_id)
        )
        if donation_id is None:
            raise NotFoundError("Allocation not found.")
        donation = _lock_donation_for_allocation(donation_id)
        allocation = db.session.scalar(
            select(Allocation)
            .options(selectinload(Allocation.items))
            .where(Allocation.id == allocation_id)
            .execution_options(populate_existing=True)
        )
        _lock_recipient_profiles(donation, {allocation.ngo_id}, user)
        current_user, profile = _allocation_scope(user)
        if current_user.role != UserRole.NGO.value or profile.id != allocation.ngo_id:
            raise NotFoundError("Assigned allocation not found.")
        if allocation.status != AllocationStatus.PENDING.value:
            raise ConflictError("Only pending allocations can receive a response.")
        resolve_remaining_donation_supply(donation.id)
        if donation.status not in (
            DonationStatus.ALLOCATED.value,
            DonationStatus.EXPIRED.value,
        ):
            raise ConflictError(
                "Donation cannot receive allocation responses in its current state."
            )
        if accept:
            if (
                is_donation_expired(donation)
                or donation.status == DonationStatus.EXPIRED.value
            ):
                raise ConflictError("Expired food cannot be accepted.")
            matching.validate_matching_donor(donation)
            matching.resolve_matching_urgency(donation)
            matching.validate_current_food_eligibility(donation)
            demand = resolve_effective_demand(allocation.ngo_id)
            if demand["total_covered_meals"] > demand["daily_capacity_meals"]:
                raise ConflictError("Current NGO capacity is exceeded.")
            for item in allocation.items:
                source = db.session.get(
                    DonationItem, item.donation_item_id, populate_existing=True
                )
                if (
                    source is None
                    or source.donation_id != donation.id
                    or source.food_category not in profile.accepted_food_categories
                ):
                    raise ConflictError("Allocated food is not currently compatible.")
            allocation.status = AllocationStatus.ACCEPTED.value
            allocation.accepted_at = datetime.now(UTC)
        else:
            allocation.status = AllocationStatus.REJECTED.value
            allocation.accepted_at = None
        create_notification(
            db.session.get(DonorProfile, donation.donor_id).user_id,
            "ALLOCATION_ACCEPTED" if accept else "ALLOCATION_REJECTED",
        )
        db.session.flush()
        all_allocations = db.session.scalars(
            _donation_allocation_statement(donation.id)
        ).all()
        if is_donation_expired(donation) and can_transition(
            donation.status, DonationStatus.EXPIRED
        ):
            transition_with_notification(donation, DonationStatus.EXPIRED)
        elif not any(
            row.status == AllocationStatus.PENDING.value for row in all_allocations
        ):
            if any(
                row.status == AllocationStatus.ACCEPTED.value for row in all_allocations
            ):
                if can_transition(donation.status, DonationStatus.ACCEPTED):
                    transition_donation(donation, DonationStatus.ACCEPTED)
            elif all(
                row.status == AllocationStatus.REJECTED.value for row in all_allocations
            ) and can_transition(donation.status, DonationStatus.FAILED):
                transition_donation(donation, DonationStatus.FAILED)
        db.session.flush()
        response = {
            "donation_id": str(donation.id),
            "donation_status": donation.status,
            "allocation": _allocation_payloads([allocation])[0],
        }
        db.session.commit()
        return response
    except Exception as exc:
        _rollback_allocation(exc)
        raise


def ensure_reservation_capacity(
    ngo: NGOProfile,
    *,
    new_inventory_meals=None,
    existing_inventory=None,
    new_capacity=None,
) -> None:
    """Caller holds the NGO lock; stock/capacity edits must honor promised meals.

    Existing stock-only behavior is unchanged when there are no incoming
    reservations. Reservation writers and inventory writers share NGOProfile as
    the synchronization row, including when the inventory table is empty.
    """
    from app.modules.allocation.demand import ACTIVE_RESERVATION_STATUSES

    if (
        db.session.scalar(
            select(Allocation.id)
            .where(
                Allocation.ngo_id == ngo.id,
                Allocation.status.in_(ACTIVE_RESERVATION_STATUSES),
            )
            .limit(1)
        )
        is None
    ):
        return
    demand = resolve_effective_demand(ngo.id)
    covered = demand["total_covered_meals"]
    if new_inventory_meals is not None:
        if (
            existing_inventory is not None
            and existing_inventory.expires_at
            > datetime.fromisoformat(demand["inventory_as_of"])
        ):
            covered -= existing_inventory.available_meals
        covered += new_inventory_meals
    capacity = ngo.daily_capacity_meals if new_capacity is None else new_capacity
    if covered > capacity:
        raise ConflictError(
            "This change would exceed capacity already promised to incoming allocations."
        )
