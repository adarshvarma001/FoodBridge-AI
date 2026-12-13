"""API routes for administrator profile verification."""

from flask import Blueprint, request

from app.core.responses import success_response
from app.models import UserRole
from app.modules.admin.schemas import VerifyProfileSchema
from app.modules.admin.services import (
    get_pending_profiles,
    verify_profile,
)
from app.modules.auth.decorators import roles_required

admin_bp = Blueprint("admin", __name__)

verify_profile_schema = VerifyProfileSchema()


@admin_bp.get("/profiles/pending")
@roles_required(UserRole.ADMIN)
def pending_profiles():
    """Retrieve profiles awaiting administrator verification."""

    return success_response(
        message="Pending profiles retrieved successfully.",
        data=get_pending_profiles(),
    )


@admin_bp.patch("/profiles/<uuid:user_id>/verify")
@roles_required(UserRole.ADMIN)
def update_verification(user_id):
    """Approve or revoke a user's verification."""

    data = verify_profile_schema.load(request.get_json())

    profile = verify_profile(
        user_id=user_id,
        is_verified=data["is_verified"],
    )

    message = (
        "Profile verified successfully."
        if data["is_verified"]
        else "Profile verification revoked successfully."
    )

    return success_response(
        message=message,
        data=profile,
    )
