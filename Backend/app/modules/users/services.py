"""Business logic for user account management."""

from app.core.exceptions import (
    UnauthorizedError,
    ValidationError,
)
from app.extensions import db
from app.models import User, UserRole
from app.modules.auth.security import (
    hash_password,
    verify_password,
)
from app.modules.auth.services import serialize_user


def update_user(user: User, data: dict) -> dict:
    """Update the authenticated user's personal information."""

    if "full_name" in data:
        user.full_name = data["full_name"]

    if "phone" in data:
        user.phone = data["phone"]

    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise

    return serialize_user(user)


def change_password(user: User, data: dict) -> None:
    """Change the authenticated user's password."""

    current_password = data["current_password"]
    new_password = data["new_password"]

    if not verify_password(
        current_password,
        user.password_hash,
    ):
        raise UnauthorizedError("Current password is incorrect.")

    if user.role == UserRole.ADMIN.value and len(new_password) < 12:
        raise ValidationError(
            "Administrator passwords must contain at least 12 characters."
        )

    user.password_hash = hash_password(new_password)

    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise
