"""Business logic for volunteer management."""

from geoalchemy2.shape import to_shape
from sqlalchemy import select

from app.core.exceptions import (
    ConflictError,
    NotFoundError,
)
from app.extensions import db
from app.models import User, VolunteerProfile
from app.modules.auth.services import serialize_user
from app.modules.locations.services import create_point


def get_volunteer_profile(
    user: User,
    *,
    for_update: bool = False,
) -> VolunteerProfile:
    """Retrieve the authenticated volunteer's profile."""

    statement = select(VolunteerProfile).where(VolunteerProfile.user_id == user.id)
    if for_update:
        statement = statement.with_for_update().execution_options(
            populate_existing=True
        )
    profile = db.session.scalar(statement)

    if profile is None:
        raise NotFoundError("Volunteer profile not found.")

    return profile


def serialize_volunteer(
    profile: VolunteerProfile,
    user: User,
) -> dict:
    """Serialize complete volunteer information."""

    location = (
        to_shape(profile.current_location)
        if profile.current_location is not None
        else None
    )

    return {
        "id": str(profile.id),
        "user_id": str(profile.user_id),
        "vehicle_type": profile.vehicle_type,
        "vehicle_capacity_kg": float(profile.vehicle_capacity_kg),
        "is_available": profile.is_available,
        "is_verified": profile.is_verified,
        "current_location": (
            {
                "latitude": location.y,
                "longitude": location.x,
            }
            if location is not None
            else None
        ),
        "user": serialize_user(user),
        "created_at": profile.created_at.isoformat(),
        "updated_at": profile.updated_at.isoformat(),
    }


def commit_changes() -> None:
    """Commit database changes safely."""

    try:
        db.session.commit()

    except Exception:
        db.session.rollback()
        raise


def get_my_volunteer_profile(user: User) -> dict:
    """Retrieve the complete volunteer profile."""

    profile = get_volunteer_profile(user)

    return serialize_volunteer(profile, user)


def update_volunteer_profile(
    user: User,
    data: dict,
) -> dict:
    """Update volunteer vehicle information."""

    from app.modules.delivery.services import active_delivery_exists

    profile = get_volunteer_profile(user, for_update=True)
    if any(
        getattr(profile, field) != value for field, value in data.items()
    ) and db.session.scalar(select(active_delivery_exists(profile.id))):
        db.session.rollback()
        raise ConflictError("Vehicle changes are blocked while a delivery is active.")

    changed = False

    for field in (
        "vehicle_type",
        "vehicle_capacity_kg",
    ):
        if field in data and getattr(profile, field) != data[field]:
            setattr(profile, field, data[field])
            changed = True

    if changed:
        # Vehicle changes require re-verification.
        profile.is_verified = False

        # Prevent assignment until verified again.
        profile.is_available = False

        commit_changes()

    return serialize_volunteer(profile, user)


def update_availability(
    user: User,
    data: dict,
) -> dict:
    """Update volunteer delivery availability."""

    profile = get_volunteer_profile(user, for_update=True)

    is_available = data["is_available"]

    if is_available:
        if not profile.is_verified:
            raise ConflictError(
                "Volunteer profile must be verified before becoming available."
            )

        if not profile.vehicle_type:
            raise ConflictError("Vehicle type must be configured.")

        if profile.vehicle_capacity_kg <= 0:
            raise ConflictError("Vehicle capacity must be greater than zero.")

        if profile.current_location is None:
            raise ConflictError("Current location must be configured.")

    profile.is_available = is_available

    commit_changes()

    return serialize_volunteer(profile, user)


def update_location(
    user: User,
    data: dict,
) -> dict:
    """Update volunteer geographical location."""

    profile = get_volunteer_profile(user, for_update=True)

    profile.current_location = create_point(
        latitude=data["latitude"],
        longitude=data["longitude"],
    )

    commit_changes()

    return serialize_volunteer(profile, user)
