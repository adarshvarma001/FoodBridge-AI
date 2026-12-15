"""Business logic for NGO food inventory management."""

from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select

from app.core.exceptions import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ValidationError,
)
from app.extensions import db
from app.models import (
    NGOInventory,
    NGOProfile,
    User,
    UserRole,
)
from app.modules.inventory.schemas import (
    FOOD_CATEGORIES,
    ConsumeInventorySchema,
    CreateInventorySchema,
    UpdateInventorySchema,
)


def resolve_inventory_ngo(
    user: User,
    ngo_id: UUID | None = None,
    *,
    ngo_only: bool = False,
    for_update: bool = False,
) -> NGOProfile:
    """Resolve an NGO accessible to the current user."""

    if not user.is_active:
        raise ForbiddenError("User account is inactive.")

    statement = select(NGOProfile)

    if user.role == UserRole.NGO.value:
        statement = statement.where(NGOProfile.user_id == user.id)

        if ngo_id is not None:
            statement = statement.where(NGOProfile.id == ngo_id)

    elif user.role == UserRole.ADMIN.value:
        if ngo_only:
            raise ForbiddenError("Only NGOs can manage inventory.")

        if ngo_id is None:
            raise ValidationError("ngo_id is required for administrator access.")

        statement = statement.where(NGOProfile.id == ngo_id)

    else:
        raise ForbiddenError("You do not have permission to access inventory.")

    statement = statement.execution_options(populate_existing=True)

    if for_update:
        statement = statement.with_for_update()

    ngo = db.session.scalar(statement)

    if ngo is None:
        raise NotFoundError("NGO profile not found.")

    if user.role == UserRole.NGO.value:
        if not ngo.is_active:
            raise ForbiddenError("NGO profile is inactive.")

        if not ngo.is_verified:
            raise ForbiddenError("NGO profile must be verified.")

    return ngo


def get_inventory_status(
    inventory: NGOInventory,
    *,
    now: datetime | None = None,
) -> str:
    """Calculate inventory status dynamically."""

    if now is None:
        now = datetime.now(UTC)

    if inventory.available_meals == 0 and inventory.quantity_kg == 0:
        return "CONSUMED"

    if inventory.expires_at <= now:
        return "EXPIRED"

    return "AVAILABLE"


def serialize_inventory(
    inventory: NGOInventory,
    *,
    now: datetime | None = None,
) -> dict:
    """Serialize an inventory batch."""

    return {
        "id": str(inventory.id),
        "ngo_id": str(inventory.ngo_id),
        "food_category": inventory.food_category,
        "available_meals": inventory.available_meals,
        "quantity_kg": format(
            inventory.quantity_kg,
            ".2f",
        ),
        "expires_at": inventory.expires_at.isoformat(),
        "status": get_inventory_status(
            inventory,
            now=now,
        ),
        "created_at": inventory.created_at.isoformat(),
        "updated_at": inventory.updated_at.isoformat(),
    }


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


def get_inventory_record(
    ngo_id: UUID,
    inventory_id: UUID,
    *,
    for_update: bool = False,
) -> NGOInventory:
    """Retrieve an inventory batch belonging to an NGO."""

    statement = (
        select(NGOInventory)
        .where(
            NGOInventory.id == inventory_id,
            NGOInventory.ngo_id == ngo_id,
        )
        .execution_options(populate_existing=True)
    )

    if for_update:
        statement = statement.with_for_update()

    inventory = db.session.scalar(statement)

    if inventory is None:
        raise NotFoundError("Inventory batch not found.")

    return inventory


def create_inventory(
    user: User,
    data: dict,
    *,
    ngo_id: UUID | None = None,
) -> dict:
    """Create an authorized NGO inventory batch."""

    try:
        ngo = resolve_inventory_ngo(
            user,
            ngo_id,
            ngo_only=True,
            for_update=True,
        )

        # Revalidate normalized service input.
        payload = dict(data)

        if isinstance(
            payload.get("expires_at"),
            datetime,
        ):
            payload["expires_at"] = payload["expires_at"].isoformat()

        validated = CreateInventorySchema().load(payload)

        from app.modules.allocation.services import ensure_reservation_capacity

        ensure_reservation_capacity(
            ngo, new_inventory_meals=validated["available_meals"]
        )

        inventory = NGOInventory(
            ngo_id=ngo.id,
            **validated,
        )

        db.session.add(inventory)
        db.session.flush()

        result = serialize_inventory(inventory)

        db.session.commit()

        return result

    except Exception:
        db.session.rollback()
        raise


def get_inventory(
    user: User,
    inventory_id: UUID,
    *,
    ngo_id: UUID | None = None,
) -> dict:
    """Retrieve an authorized inventory batch."""

    ngo = resolve_inventory_ngo(
        user,
        ngo_id,
    )

    inventory = get_inventory_record(
        ngo.id,
        inventory_id,
    )

    return serialize_inventory(inventory)


def list_inventory(
    user: User,
    filters: dict,
) -> dict:
    """Retrieve paginated NGO inventory batches."""

    ngo = resolve_inventory_ngo(
        user,
        filters.get("ngo_id"),
    )

    now = datetime.now(UTC)

    statement = select(NGOInventory).where(NGOInventory.ngo_id == ngo.id)

    food_category = filters.get("food_category")

    status = filters.get("status")

    if food_category is not None:
        statement = statement.where(NGOInventory.food_category == food_category)

    if status == "AVAILABLE":
        statement = statement.where(
            NGOInventory.available_meals > 0,
            NGOInventory.quantity_kg > 0,
            NGOInventory.expires_at > now,
        )

    elif status == "CONSUMED":
        statement = statement.where(
            NGOInventory.available_meals == 0,
            NGOInventory.quantity_kg == 0,
        )

    elif status == "EXPIRED":
        statement = statement.where(
            NGOInventory.available_meals > 0,
            NGOInventory.quantity_kg > 0,
            NGOInventory.expires_at <= now,
        )

    elif status is not None:
        raise ValidationError("Invalid inventory status.")

    statement = statement.order_by(
        NGOInventory.expires_at.asc(),
        NGOInventory.created_at.desc(),
        NGOInventory.id.desc(),
    )

    pagination = db.paginate(
        statement,
        page=filters.get("page", 1),
        per_page=filters.get("per_page", 20),
        max_per_page=100,
        error_out=False,
    )

    return {
        "ngo_id": str(ngo.id),
        "records": [
            serialize_inventory(
                inventory,
                now=now,
            )
            for inventory in pagination.items
        ],
        "pagination": serialize_pagination(pagination),
    }


def ensure_inventory_available(
    inventory: NGOInventory,
    *,
    now: datetime | None = None,
) -> None:
    """Prevent modifications to closed inventory batches."""

    status = get_inventory_status(
        inventory,
        now=now,
    )

    if status == "EXPIRED":
        raise ConflictError("Expired inventory cannot be modified.")

    if status == "CONSUMED":
        raise ConflictError("Consumed inventory cannot be modified.")


def ensure_stock_consistency(
    meals: int,
    quantity,
) -> None:
    """Validate final inventory stock quantities."""

    if meals < 0 or quantity < 0:
        raise ConflictError("Inventory stock cannot be negative.")

    if (meals == 0) != (quantity == 0):
        raise ValidationError(
            "Remaining meals and quantity must both be positive or both be zero."
        )


def update_inventory(
    user: User,
    inventory_id: UUID,
    data: dict,
    *,
    ngo_id: UUID | None = None,
) -> dict:
    """Correct an existing available inventory batch."""

    try:
        ngo = resolve_inventory_ngo(
            user,
            ngo_id,
            ngo_only=True,
            for_update=True,
        )

        inventory = get_inventory_record(
            ngo.id,
            inventory_id,
            for_update=True,
        )

        now = datetime.now(UTC)

        ensure_inventory_available(
            inventory,
            now=now,
        )

        payload = dict(data)

        if isinstance(
            payload.get("expires_at"),
            datetime,
        ):
            payload["expires_at"] = payload["expires_at"].isoformat()

        validated = UpdateInventorySchema().load(payload)

        meals = validated.get(
            "available_meals",
            inventory.available_meals,
        )

        quantity = validated.get(
            "quantity_kg",
            inventory.quantity_kg,
        )

        ensure_stock_consistency(
            meals,
            quantity,
        )

        expires_at = validated.get(
            "expires_at",
            inventory.expires_at,
        )

        if expires_at <= datetime.now(UTC):
            raise ConflictError("Inventory expiry has been reached.")

        from app.modules.allocation.services import ensure_reservation_capacity

        ensure_reservation_capacity(
            ngo, new_inventory_meals=meals, existing_inventory=inventory
        )

        for field, value in validated.items():
            setattr(
                inventory,
                field,
                value,
            )

        db.session.flush()
        db.session.refresh(inventory)

        result = serialize_inventory(inventory)

        db.session.commit()

        return result

    except Exception:
        db.session.rollback()
        raise


def consume_inventory(
    user: User,
    inventory_id: UUID,
    data: dict,
    *,
    ngo_id: UUID | None = None,
) -> dict:
    """Deduct consumed meals and food weight."""

    try:
        ngo = resolve_inventory_ngo(
            user,
            ngo_id,
            ngo_only=True,
            for_update=True,
        )

        inventory = get_inventory_record(
            ngo.id,
            inventory_id,
            for_update=True,
        )

        ensure_inventory_available(inventory)

        validated = ConsumeInventorySchema().load(data)

        consumed_meals = validated["consumed_meals"]

        consumed_quantity = validated["consumed_quantity_kg"]

        if consumed_meals > inventory.available_meals:
            raise ConflictError(
                "Consumed meals exceed available stock.",
                details={
                    "available_meals": (inventory.available_meals),
                    "requested_meals": consumed_meals,
                },
            )

        if consumed_quantity > inventory.quantity_kg:
            raise ConflictError(
                "Consumed quantity exceeds available stock.",
                details={
                    "available_quantity_kg": format(
                        inventory.quantity_kg,
                        ".2f",
                    ),
                    "requested_quantity_kg": format(
                        consumed_quantity,
                        ".2f",
                    ),
                },
            )

        remaining_meals = inventory.available_meals - consumed_meals

        remaining_quantity = inventory.quantity_kg - consumed_quantity

        ensure_stock_consistency(
            remaining_meals,
            remaining_quantity,
        )

        ensure_inventory_available(inventory)

        inventory.available_meals = remaining_meals

        inventory.quantity_kg = remaining_quantity

        db.session.flush()
        db.session.refresh(inventory)

        result = serialize_inventory(inventory)

        db.session.commit()

        return result

    except Exception:
        db.session.rollback()
        raise


def aggregate_available_inventory(
    ngo_id: UUID,
    *,
    as_of: datetime | None = None,
) -> dict:
    """Aggregate usable inventory for an NGO."""

    now = datetime.now(UTC)

    if as_of is None:
        as_of = now

    if (
        not isinstance(as_of, datetime)
        or as_of.tzinfo is None
        or as_of.utcoffset() is None
    ):
        raise ValidationError("Inventory cutoff must be a timezone-aware datetime.")

    as_of = as_of.astimezone(UTC)

    # A past cutoff must not make expired stock available.
    as_of = max(as_of, now)

    ngo = db.session.get(NGOProfile, ngo_id)

    if ngo is None:
        raise NotFoundError("NGO profile not found.")

    statement = (
        select(
            NGOInventory.food_category,
            func.count(NGOInventory.id).label("batch_count"),
            func.sum(NGOInventory.available_meals).label("total_meals"),
            func.sum(NGOInventory.quantity_kg).label("total_quantity_kg"),
            func.min(NGOInventory.expires_at).label("earliest_expiry"),
        )
        .where(
            NGOInventory.ngo_id == ngo_id,
            NGOInventory.available_meals > 0,
            NGOInventory.quantity_kg > 0,
            NGOInventory.expires_at > as_of,
        )
        .group_by(NGOInventory.food_category)
    )

    rows = db.session.execute(statement).all()

    categories = {
        category: {
            "food_category": category,
            "available_batches": 0,
            "available_meals": 0,
            "quantity_kg": "0.00",
            "earliest_expiry": None,
        }
        for category in FOOD_CATEGORIES
    }

    total_batches = 0
    total_meals = 0
    total_quantity = Decimal("0.00")
    earliest_expiry = None

    for row in rows:
        batch_count = int(row.batch_count)
        meal_count = int(row.total_meals)
        quantity = row.total_quantity_kg

        categories[row.food_category] = {
            "food_category": row.food_category,
            "available_batches": batch_count,
            "available_meals": meal_count,
            "quantity_kg": format(
                quantity,
                ".2f",
            ),
            "earliest_expiry": (row.earliest_expiry.isoformat()),
        }

        total_batches += batch_count
        total_meals += meal_count
        total_quantity += quantity

        if earliest_expiry is None or row.earliest_expiry < earliest_expiry:
            earliest_expiry = row.earliest_expiry

    return {
        "ngo_id": str(ngo_id),
        "as_of": as_of.isoformat(),
        "available_batches": total_batches,
        "available_meals": total_meals,
        "quantity_kg": format(
            total_quantity,
            ".2f",
        ),
        "earliest_expiry": (
            earliest_expiry.isoformat() if earliest_expiry is not None else None
        ),
        "categories": list(categories.values()),
    }


def get_inventory_summary(
    user: User,
    *,
    ngo_id: UUID | None = None,
) -> dict:
    """Retrieve an authorized NGO inventory summary."""

    ngo = resolve_inventory_ngo(
        user,
        ngo_id,
    )

    return aggregate_available_inventory(ngo.id)
