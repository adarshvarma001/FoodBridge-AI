"""Business logic for surplus food donation management."""

from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.core.exceptions import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
)
from app.extensions import db
from app.models import (
    Address,
    Donation,
    DonationItem,
    DonationStatus,
    User,
)
from app.modules.donations.lifecycle import (
    can_transition,
    is_donation_expired,
    transition_donation,
)
from app.modules.donations.schemas import CreateDonationSchema
from app.modules.donors.services import get_donor_profile
from app.modules.locations.services import serialize_address
from app.modules.notifications.donation_events import transition_with_notification


def serialize_donation_item(item: DonationItem) -> dict:
    """Serialize an individual donation food item."""

    return {
        "id": str(item.id),
        "donation_id": str(item.donation_id),
        "food_type": item.food_type,
        "food_category": item.food_category,
        "quantity_kg": float(item.quantity_kg),
        "meal_count": item.meal_count,
        "prepared_at": item.prepared_at.isoformat(),
        "usable_until": item.usable_until.isoformat(),
        "storage_condition": item.storage_condition,
        "packaging_type": item.packaging_type,
        "created_at": item.created_at.isoformat(),
        "updated_at": item.updated_at.isoformat(),
    }


def serialize_donation(donation: Donation) -> dict:
    """Serialize a donation and all its food items."""

    address = db.session.get(
        Address,
        donation.pickup_address_id,
    )

    items = [serialize_donation_item(item) for item in donation.items]

    total_quantity = sum(
        (item.quantity_kg for item in donation.items),
        Decimal("0.00"),
    )

    total_meals = sum(item.meal_count for item in donation.items)

    return {
        "id": str(donation.id),
        "donor_id": str(donation.donor_id),
        "pickup_address_id": str(donation.pickup_address_id),
        "pickup_address": (serialize_address(address) if address is not None else None),
        "status": donation.status,
        "pickup_deadline": (donation.pickup_deadline.isoformat()),
        "notes": donation.notes,
        "items": items,
        "total_items": len(items),
        "total_quantity_kg": float(total_quantity),
        "total_meals": total_meals,
        "created_at": donation.created_at.isoformat(),
        "updated_at": donation.updated_at.isoformat(),
    }


def create_donation(
    user: User,
    data: dict,
) -> dict:
    """Create a donation with multiple food items."""

    donor = get_donor_profile(user, for_update=True)
    account = db.session.get(User, user.id, populate_existing=True)
    if account is None or not account.is_active:
        raise ForbiddenError("An active donor account is required.")

    if not donor.is_verified:
        raise ForbiddenError(
            "Donor profile must be verified before creating donations."
        )

    if donor.address_id is None:
        raise ConflictError("A pickup address must be configured.")

    address = db.session.get(
        Address,
        donor.address_id,
    )

    if address is None:
        raise NotFoundError("Pickup address not found.")

    donation = Donation(
        donor_id=donor.id,
        pickup_address_id=address.id,
        status=DonationStatus.CREATED.value,
        pickup_deadline=data["pickup_deadline"],
        notes=data.get("notes"),
    )

    for item_data in data["items"]:
        item = DonationItem(
            food_type=item_data["food_type"],
            food_category=item_data["food_category"],
            quantity_kg=item_data["quantity_kg"],
            meal_count=item_data["meal_count"],
            prepared_at=item_data["prepared_at"],
            usable_until=item_data["usable_until"],
            storage_condition=item_data["storage_condition"],
            packaging_type=item_data["packaging_type"],
        )

        donation.items.append(item)

    try:
        db.session.add(donation)
        db.session.commit()

    except Exception:
        db.session.rollback()
        raise

    return serialize_donation(donation)


def get_owned_donation(
    user: User,
    donation_id: UUID,
    *,
    for_update: bool = False,
) -> Donation:
    """Retrieve a donation owned by the authenticated donor."""

    donor = get_donor_profile(user)

    statement = (
        select(Donation)
        .options(selectinload(Donation.items))
        .where(
            Donation.id == donation_id,
            Donation.donor_id == donor.id,
        )
    )

    if for_update:
        statement = statement.with_for_update()

    donation = db.session.scalar(statement)

    if donation is None:
        raise NotFoundError("Donation not found.")

    return donation


def get_donation_details(
    user: User,
    donation_id: UUID,
) -> dict:
    """Retrieve complete details of an owned donation."""

    donation = get_owned_donation(
        user,
        donation_id,
    )

    return serialize_donation(donation)


def list_donations(
    user: User,
    filters: dict,
) -> dict:
    """Retrieve paginated donations owned by a donor."""

    donor = get_donor_profile(user)

    statement = (
        select(Donation)
        .options(selectinload(Donation.items))
        .where(Donation.donor_id == donor.id)
    )

    if "status" in filters:
        statement = statement.where(Donation.status == filters["status"])

    if filters["sort_order"] == "asc":
        statement = statement.order_by(
            Donation.created_at.asc(),
            Donation.id.asc(),
        )

    else:
        statement = statement.order_by(
            Donation.created_at.desc(),
            Donation.id.desc(),
        )

    pagination = db.paginate(
        statement,
        page=filters["page"],
        per_page=filters["per_page"],
        max_per_page=100,
        error_out=False,
    )

    return {
        "donations": [serialize_donation(donation) for donation in pagination.items],
        "pagination": {
            "page": pagination.page,
            "per_page": pagination.per_page,
            "total": pagination.total,
            "total_pages": pagination.pages,
            "has_next": pagination.has_next,
            "has_previous": pagination.has_prev,
        },
        "filters": {
            "status": filters.get("status"),
            "sort_order": filters["sort_order"],
        },
    }


def donation_item_to_input(item: DonationItem) -> dict:
    """Convert an existing food item into validation input."""

    return {
        "food_type": item.food_type,
        "food_category": item.food_category,
        "quantity_kg": str(item.quantity_kg),
        "meal_count": item.meal_count,
        "prepared_at": item.prepared_at.isoformat(),
        "usable_until": item.usable_until.isoformat(),
        "storage_condition": item.storage_condition,
        "packaging_type": item.packaging_type,
    }


def update_donation(
    user: User,
    donation_id: UUID,
    data: dict,
) -> dict:
    """Update a donation before prioritization."""

    try:
        donation = get_owned_donation(
            user,
            donation_id,
            for_update=True,
        )

        donor = get_donor_profile(user)

        if not donor.is_verified:
            raise ForbiddenError(
                "Donor profile must be verified before updating donations."
            )

        if donation.status != DonationStatus.CREATED.value:
            raise ConflictError("Only donations in CREATED status can be updated.")

        now = datetime.now(UTC)

        if donation.pickup_deadline <= now:
            raise ConflictError("The donation pickup deadline has passed.")

        if any(item.usable_until <= now for item in donation.items):
            raise ConflictError("The donation contains expired food.")

        merged_data = {
            "pickup_deadline": donation.pickup_deadline.isoformat(),
            "notes": donation.notes,
            "items": [donation_item_to_input(item) for item in donation.items],
        }

        if "pickup_deadline" in data:
            merged_data["pickup_deadline"] = data["pickup_deadline"].isoformat()

        if "notes" in data:
            merged_data["notes"] = data["notes"]

        if "items" in data:
            merged_data["items"] = [
                {
                    **item,
                    "quantity_kg": str(item["quantity_kg"]),
                    "prepared_at": item["prepared_at"].isoformat(),
                    "usable_until": item["usable_until"].isoformat(),
                }
                for item in data["items"]
            ]

        validated = CreateDonationSchema().load(merged_data)

        donation.pickup_deadline = validated["pickup_deadline"]
        donation.notes = validated.get("notes")

        if "items" in data:
            donation.items.clear()

            for item_data in validated["items"]:
                donation.items.append(DonationItem(**item_data))

        donation.updated_at = now

        db.session.commit()

    except Exception:
        db.session.rollback()
        raise

    return serialize_donation(donation)


def cancel_donation(
    user: User,
    donation_id: UUID,
) -> dict:
    """Cancel a donation using centralized lifecycle rules."""

    try:
        donation = get_owned_donation(
            user,
            donation_id,
            for_update=True,
        )

        if donation.status == DonationStatus.CANCELLED.value:
            result = serialize_donation(donation)

            db.session.rollback()

            return result

        if not can_transition(
            donation.status,
            DonationStatus.CANCELLED,
        ):
            raise ConflictError(
                "This donation cannot be cancelled in its current status."
            )

        transition_donation(
            donation,
            DonationStatus.CANCELLED,
        )

        db.session.commit()

    except Exception:
        db.session.rollback()
        raise

    return serialize_donation(donation)


def expire_pending_donations() -> dict:
    """Expire donations that have not entered allocation."""

    now = datetime.now(UTC)

    eligible_statuses = [
        DonationStatus.CREATED.value,
        DonationStatus.PRIORITIZED.value,
        DonationStatus.MATCHED.value,
    ]

    expired_ids = []

    try:
        statement = (
            select(Donation)
            .options(selectinload(Donation.items))
            .where(Donation.status.in_(eligible_statuses))
            .order_by(Donation.id)
            .with_for_update(skip_locked=True)
        )

        donations = db.session.scalars(statement).all()

        for donation in donations:
            if not is_donation_expired(
                donation,
                now=now,
            ):
                continue

            transition_with_notification(
                donation,
                DonationStatus.EXPIRED,
            )

            expired_ids.append(str(donation.id))

        db.session.commit()

    except Exception:
        db.session.rollback()
        raise

    return {
        "checked_count": len(donations),
        "expired_count": len(expired_ids),
        "expired_donation_ids": expired_ids,
        "checked_at": now.isoformat(),
    }
