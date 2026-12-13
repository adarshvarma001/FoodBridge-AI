"""API routes for user account management."""

from flask import Blueprint, g, request

from app.core.responses import success_response
from app.extensions import limiter
from app.modules.auth.decorators import authenticated_required
from app.modules.users.schemas import (
    ChangePasswordSchema,
    UpdateUserSchema,
)
from app.modules.users.services import (
    change_password,
    update_user,
)

users_bp = Blueprint("users", __name__)

update_user_schema = UpdateUserSchema()
change_password_schema = ChangePasswordSchema()


@users_bp.patch("/me")
@authenticated_required
def update_me():
    """Update the authenticated user's information."""

    payload = request.get_json()
    data = update_user_schema.load(payload)

    user = update_user(g.current_user, data)

    return success_response(
        message="User information updated successfully.",
        data=user,
        status_code=200,
    )


@users_bp.post("/change-password")
@limiter.limit("5 per minute")
@authenticated_required
def update_password():
    """Change the authenticated user's password."""

    payload = request.get_json()
    data = change_password_schema.load(payload)

    change_password(g.current_user, data)

    return success_response(
        message="Password changed successfully.",
        status_code=200,
    )
