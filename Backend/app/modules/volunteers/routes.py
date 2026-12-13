"""API routes for volunteer management."""

from flask import Blueprint, g, request

from app.core.responses import success_response
from app.models import UserRole
from app.modules.auth.decorators import roles_required
from app.modules.volunteers.schemas import (
    AvailabilitySchema,
    UpdateVolunteerSchema,
    VolunteerLocationSchema,
)
from app.modules.volunteers.services import (
    get_my_volunteer_profile,
    update_availability,
    update_location,
    update_volunteer_profile,
)

volunteers_bp = Blueprint("volunteers", __name__)

update_volunteer_schema = UpdateVolunteerSchema()
availability_schema = AvailabilitySchema()
location_schema = VolunteerLocationSchema()


@volunteers_bp.get("/me")
@roles_required(UserRole.VOLUNTEER)
def my_profile():
    """Retrieve the authenticated volunteer profile."""

    return success_response(
        message="Volunteer profile retrieved successfully.",
        data=get_my_volunteer_profile(g.current_user),
    )


@volunteers_bp.patch("/me")
@roles_required(UserRole.VOLUNTEER)
def update_profile():
    """Update volunteer vehicle information."""

    data = update_volunteer_schema.load(request.get_json())

    profile = update_volunteer_profile(
        g.current_user,
        data,
    )

    return success_response(
        message="Volunteer profile updated successfully.",
        data=profile,
    )


@volunteers_bp.patch("/availability")
@roles_required(UserRole.VOLUNTEER)
def availability():
    """Update volunteer availability."""

    data = availability_schema.load(request.get_json())

    profile = update_availability(
        g.current_user,
        data,
    )

    return success_response(
        message="Volunteer availability updated successfully.",
        data=profile,
    )


@volunteers_bp.patch("/location")
@roles_required(UserRole.VOLUNTEER)
def location():
    """Update volunteer current location."""

    data = location_schema.load(request.get_json())

    profile = update_location(
        g.current_user,
        data,
    )

    return success_response(
        message="Volunteer location updated successfully.",
        data=profile,
    )
