"""Business logic for administrator profile verification."""

from uuid import UUID

from sqlalchemy import select

from app.core.exceptions import (
    ConflictError,
    NotFoundError,
)
from app.extensions import db
from app.models import (
    DonorProfile,
    NGOProfile,
    User,
    UserRole,
    VolunteerProfile,
)
from app.modules.donors.services import serialize_donor
from app.modules.ngos.services import serialize_ngo
from app.modules.volunteers.services import serialize_volunteer

PROFILE_MODELS = {
    UserRole.DONOR.value: DonorProfile,
    UserRole.NGO.value: NGOProfile,
    UserRole.VOLUNTEER.value: VolunteerProfile,
}

PROFILE_SERIALIZERS = {
    UserRole.DONOR.value: serialize_donor,
    UserRole.NGO.value: serialize_ngo,
    UserRole.VOLUNTEER.value: serialize_volunteer,
}


def get_pending_profiles() -> dict:
    """Retrieve active users awaiting verification."""

    result = {
        "donors": [],
        "ngos": [],
        "volunteers": [],
    }

    role_keys = {
        UserRole.DONOR.value: "donors",
        UserRole.NGO.value: "ngos",
        UserRole.VOLUNTEER.value: "volunteers",
    }

    for role, model in PROFILE_MODELS.items():
        statement = (
            select(model, User)
            .join(User, model.user_id == User.id)
            .where(
                model.is_verified.is_(False),
                User.is_active.is_(True),
                User.role == role,
            )
            .order_by(model.created_at)
        )

        rows = db.session.execute(statement).all()

        serializer = PROFILE_SERIALIZERS[role]

        for profile, user in rows:
            result[role_keys[role]].append(serializer(profile, user))

    result["counts"] = {
        "donors": len(result["donors"]),
        "ngos": len(result["ngos"]),
        "volunteers": len(result["volunteers"]),
    }

    result["counts"]["total"] = sum(result["counts"].values())

    return result


def get_target_profile(user_id: UUID, *, for_update=False):
    """Retrieve a user and their role-specific profile."""

    user = db.session.get(User, user_id)

    if user is None:
        raise NotFoundError("User not found.")

    model = PROFILE_MODELS.get(user.role)

    if model is None:
        raise ConflictError("This user role does not support profile verification.")

    statement = select(model).where(model.user_id == user.id)
    if for_update:
        statement = statement.with_for_update().execution_options(
            populate_existing=True
        )
    profile = db.session.scalar(statement)

    if profile is None:
        raise NotFoundError("User profile not found.")

    return user, profile


def validate_verification(user: User, profile) -> None:
    """Check minimum profile approval requirements."""

    if not user.is_active:
        raise ConflictError("Inactive users cannot be verified.")

    if user.role == UserRole.DONOR.value:
        if not profile.donor_type:
            raise ConflictError("Donor type must be configured.")

        if profile.address_id is None:
            raise ConflictError("Donor pickup address must be configured.")

    elif user.role == UserRole.NGO.value:
        if not profile.is_active:
            raise ConflictError("Inactive NGOs cannot be verified.")

        if not all(
            (
                profile.organization_name,
                profile.ngo_type,
                profile.beneficiary_group,
            )
        ):
            raise ConflictError("NGO organization information is incomplete.")

        if profile.address_id is None:
            raise ConflictError("NGO address must be configured.")

        if profile.daily_capacity_meals <= 0:
            raise ConflictError("NGO meal capacity must be greater than zero.")

    elif user.role == UserRole.VOLUNTEER.value:
        if not profile.vehicle_type:
            raise ConflictError("Volunteer vehicle type must be configured.")

        if profile.vehicle_capacity_kg <= 0:
            raise ConflictError("Volunteer vehicle capacity must be greater than zero.")


def verify_profile(
    user_id: UUID,
    is_verified: bool,
) -> dict:
    """Approve or revoke a user's profile verification."""

    from app.modules.notifications.services import create_notification

    try:
        user, profile = get_target_profile(user_id, for_update=True)
        if is_verified:
            validate_verification(user, profile)
        changed = profile.is_verified != is_verified
        profile.is_verified = is_verified
        if user.role == UserRole.VOLUNTEER.value and not is_verified:
            profile.is_available = False
        if changed:
            create_notification(
                user.id,
                "PROFILE_VERIFIED" if is_verified else "PROFILE_VERIFICATION_REVOKED",
            )
        db.session.commit()

    except Exception:
        db.session.rollback()
        raise

    serializer = PROFILE_SERIALIZERS[user.role]

    return serializer(profile, user)
