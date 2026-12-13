"""API routes for location management."""

from flask import Blueprint, g, request

from app.core.responses import success_response
from app.models import UserRole
from app.modules.auth.decorators import (
    authenticated_required,
    roles_required,
)
from app.modules.locations.schemas import (
    AddressSchema,
    UpdateAddressSchema,
)
from app.modules.locations.services import (
    create_address,
    get_my_address,
    list_cities,
    update_address,
)

locations_bp = Blueprint("locations", __name__)

address_schema = AddressSchema()
update_address_schema = UpdateAddressSchema()


@locations_bp.get("/cities")
@authenticated_required
def cities():
    """Retrieve supported cities."""

    return success_response(
        message="Cities retrieved successfully.",
        data=list_cities(),
    )


@locations_bp.post("/addresses")
@roles_required(UserRole.DONOR, UserRole.NGO)
def add_address():
    """Create an address for the authenticated user."""

    data = address_schema.load(request.get_json())

    address = create_address(g.current_user, data)

    return success_response(
        message="Address created successfully.",
        data=address,
        status_code=201,
    )


@locations_bp.get("/addresses/me")
@roles_required(UserRole.DONOR, UserRole.NGO)
def my_address():
    """Retrieve the authenticated user's address."""

    return success_response(
        message="Address retrieved successfully.",
        data=get_my_address(g.current_user),
    )


@locations_bp.patch("/addresses/me")
@roles_required(UserRole.DONOR, UserRole.NGO)
def edit_address():
    """Update the authenticated user's address."""

    data = update_address_schema.load(request.get_json())

    address = update_address(g.current_user, data)

    return success_response(
        message="Address updated successfully.",
        data=address,
    )
