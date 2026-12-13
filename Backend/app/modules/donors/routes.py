"""API routes for donor profile management."""

from flask import Blueprint, g, request

from app.core.responses import success_response
from app.models import UserRole
from app.modules.auth.decorators import roles_required
from app.modules.donors.schemas import UpdateDonorSchema
from app.modules.donors.services import (
    get_my_donor_profile,
    update_donor_profile,
)

donors_bp = Blueprint("donors", __name__)

update_donor_schema = UpdateDonorSchema()


@donors_bp.get("/me")
@roles_required(UserRole.DONOR)
def my_profile():
    """Retrieve the authenticated donor's profile."""

    profile = get_my_donor_profile(g.current_user)

    return success_response(
        message="Donor profile retrieved successfully.",
        data=profile,
        status_code=200,
    )


@donors_bp.patch("/me")
@roles_required(UserRole.DONOR)
def update_profile():
    """Update the authenticated donor's profile."""

    data = update_donor_schema.load(request.get_json())

    profile = update_donor_profile(
        g.current_user,
        data,
    )

    return success_response(
        message="Donor profile updated successfully.",
        data=profile,
        status_code=200,
    )
