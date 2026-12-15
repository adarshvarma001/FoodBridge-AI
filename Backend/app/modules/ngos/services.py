"""Business logic for NGO profile management."""

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.exceptions import (
    ConflictError,
    NotFoundError,
)
from app.extensions import db
from app.models import Address, NGOProfile, User
from app.modules.auth.services import serialize_user
from app.modules.locations.services import serialize_address

IDENTITY_FIELDS = (
    "organization_name",
    "registration_number",
    "ngo_type",
    "beneficiary_group",
)

OPERATIONAL_FIELDS = (
    "daily_capacity_meals",
    "current_beneficiaries",
    "accepted_food_categories",
)


def get_ngo_profile(user: User, *, for_update: bool = False) -> NGOProfile:
    """Retrieve the authenticated user's NGO profile."""

    statement = (
        select(NGOProfile)
        .where(NGOProfile.user_id == user.id)
        .execution_options(populate_existing=True)
    )
    if for_update:
        statement = statement.with_for_update()
    profile = db.session.scalar(statement)

    if profile is None:
        raise NotFoundError("NGO profile not found.")

    return profile


def serialize_ngo(
    profile: NGOProfile,
    user: User,
) -> dict:
    """Serialize complete NGO profile information."""

    address = None

    if profile.address_id is not None:
        address = db.session.get(
            Address,
            profile.address_id,
        )

    return {
        "id": str(profile.id),
        "user_id": str(profile.user_id),
        "organization_name": profile.organization_name,
        "registration_number": profile.registration_number,
        "ngo_type": profile.ngo_type,
        "beneficiary_group": profile.beneficiary_group,
        "daily_capacity_meals": profile.daily_capacity_meals,
        "current_beneficiaries": profile.current_beneficiaries,
        "accepted_food_categories": (profile.accepted_food_categories),
        "is_verified": profile.is_verified,
        "is_active": profile.is_active,
        "user": serialize_user(user),
        "address": (serialize_address(address) if address is not None else None),
        "created_at": profile.created_at.isoformat(),
        "updated_at": profile.updated_at.isoformat(),
    }


def get_my_ngo_profile(user: User) -> dict:
    """Retrieve the complete NGO profile."""

    profile = get_ngo_profile(user)

    return serialize_ngo(profile, user)


def update_ngo_profile(
    user: User,
    data: dict,
) -> dict:
    """Update the authenticated NGO's profile."""

    profile = get_ngo_profile(user, for_update=True)
    if "daily_capacity_meals" in data:
        from app.modules.allocation.services import ensure_reservation_capacity

        try:
            ensure_reservation_capacity(
                profile, new_capacity=data["daily_capacity_meals"]
            )
        except Exception:
            db.session.rollback()
            raise

    # Check registration number uniqueness.

    registration_number = data.get("registration_number")

    if registration_number is not None:
        existing = db.session.scalar(
            select(NGOProfile).where(
                NGOProfile.registration_number == registration_number,
                NGOProfile.id != profile.id,
            )
        )

        if existing is not None:
            raise ConflictError("Registration number already exists.")

    identity_changed = False
    operational_changed = False

    # Update organization identity information.

    for field in IDENTITY_FIELDS:
        if field in data and getattr(profile, field) != data[field]:
            setattr(profile, field, data[field])
            identity_changed = True

    # Update operational information.

    for field in OPERATIONAL_FIELDS:
        if field in data and getattr(profile, field) != data[field]:
            setattr(profile, field, data[field])
            operational_changed = True

    # Only identity changes require re-verification.

    if identity_changed:
        profile.is_verified = False

    if identity_changed or operational_changed:
        try:
            db.session.commit()

        except IntegrityError as exc:
            db.session.rollback()

            raise ConflictError("NGO profile conflicts with existing data.") from exc

        except Exception:
            db.session.rollback()
            raise

    return serialize_ngo(profile, user)
