"""API routes for surplus food donation management."""

from flask import Blueprint, g, request

from app.core.responses import success_response
from app.models import UserRole
from app.modules.auth.decorators import roles_required
from app.modules.donations.schemas import (
    CreateDonationSchema,
    DonationQuerySchema,
    UpdateDonationSchema,
)
from app.modules.donations.services import (
    cancel_donation,
    create_donation,
    get_donation_details,
    list_donations,
    update_donation,
)

donations_bp = Blueprint("donations", __name__)

create_donation_schema = CreateDonationSchema()
donation_query_schema = DonationQuerySchema()
update_donation_schema = UpdateDonationSchema()


@donations_bp.post("")
@roles_required(UserRole.DONOR)
def add_donation():
    """Create a surplus food donation."""

    data = create_donation_schema.load(request.get_json())

    donation = create_donation(
        g.current_user,
        data,
    )

    return success_response(
        message="Donation created successfully.",
        data=donation,
        status_code=201,
    )


@donations_bp.get("")
@roles_required(UserRole.DONOR)
def my_donations():
    """Retrieve the authenticated donor's donations."""

    filters = donation_query_schema.load(request.args.to_dict())

    result = list_donations(
        g.current_user,
        filters,
    )

    return success_response(
        message="Donations retrieved successfully.",
        data=result,
    )


@donations_bp.get("/<uuid:donation_id>")
@roles_required(UserRole.DONOR)
def donation_details(donation_id):
    """Retrieve an individual donation."""

    donation = get_donation_details(
        g.current_user,
        donation_id,
    )

    return success_response(
        message="Donation retrieved successfully.",
        data=donation,
    )


@donations_bp.patch("/<uuid:donation_id>")
@roles_required(UserRole.DONOR)
def edit_donation(donation_id):
    """Update an existing donation."""

    data = update_donation_schema.load(request.get_json())

    donation = update_donation(
        g.current_user,
        donation_id,
        data,
    )

    return success_response(
        message="Donation updated successfully.",
        data=donation,
    )


@donations_bp.post("/<uuid:donation_id>/cancel")
@roles_required(UserRole.DONOR)
def cancel_my_donation(donation_id):
    """Cancel an existing donation."""

    donation = cancel_donation(
        g.current_user,
        donation_id,
    )

    return success_response(
        message="Donation cancelled successfully.",
        data=donation,
    )
