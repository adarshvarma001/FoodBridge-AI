"""Business logic for donor profile management."""

from sqlalchemy import select

from app.core.exceptions import NotFoundError
from app.extensions import db
from app.models import Address, DonorProfile, User
from app.modules.auth.services import serialize_user
from app.modules.locations.services import serialize_address


def get_donor_profile(user: User, *, for_update: bool = False) -> DonorProfile:
    """Retrieve the authenticated user's donor profile."""

    statement = select(DonorProfile).where(DonorProfile.user_id == user.id)
    if for_update:
        statement = statement.with_for_update().execution_options(
            populate_existing=True
        )
    profile = db.session.scalar(statement)

    if profile is None:
        raise NotFoundError("Donor profile not found.")

    return profile


def serialize_donor(
    profile: DonorProfile,
    user: User,
) -> dict:
    """Serialize donor profile information."""

    address = None

    if profile.address_id is not None:
        address = db.session.get(
            Address,
            profile.address_id,
        )

    return {
        "id": str(profile.id),
        "user_id": str(profile.user_id),
        "donor_type": profile.donor_type,
        "organization_name": profile.organization_name,
        "is_verified": profile.is_verified,
        "user": serialize_user(user),
        "address": (serialize_address(address) if address is not None else None),
        "created_at": profile.created_at.isoformat(),
        "updated_at": profile.updated_at.isoformat(),
    }


def get_my_donor_profile(user: User) -> dict:
    """Retrieve the complete donor profile."""

    profile = get_donor_profile(user)

    return serialize_donor(profile, user)


def update_donor_profile(
    user: User,
    data: dict,
) -> dict:
    """Update the authenticated donor's profile."""

    profile = get_donor_profile(user)

    changed = False

    for field in ("donor_type", "organization_name"):
        if field in data and getattr(profile, field) != data[field]:
            setattr(profile, field, data[field])
            changed = True

    if changed:
        profile.is_verified = False

        try:
            db.session.commit()

        except Exception:
            db.session.rollback()
            raise

    return serialize_donor(profile, user)
