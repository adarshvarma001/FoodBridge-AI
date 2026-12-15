"""API routes for NGO profile management."""

from uuid import UUID

from flask import Blueprint, g, request

from app.core.responses import success_response
from app.models import UserRole
from app.modules.allocation.demand import resolve_effective_demand
from app.modules.auth.decorators import roles_required
from app.modules.ngos.schemas import UpdateNGOSchema
from app.modules.ngos.services import (
    get_my_ngo_profile,
    update_ngo_profile,
)

ngos_bp = Blueprint("ngos", __name__)

update_ngo_schema = UpdateNGOSchema()


@ngos_bp.get("/me")
@roles_required(UserRole.NGO)
def my_profile():
    """Retrieve the authenticated NGO's profile."""

    profile = get_my_ngo_profile(g.current_user)
    if request.args.get("include_demand") == "true":
        profile["effective_demand"] = resolve_effective_demand(UUID(profile["id"]))

    return success_response(
        message="NGO profile retrieved successfully.",
        data=profile,
        status_code=200,
    )


@ngos_bp.patch("/me")
@roles_required(UserRole.NGO)
def update_profile():
    """Update the authenticated NGO's profile."""

    data = update_ngo_schema.load(request.get_json())

    profile = update_ngo_profile(
        g.current_user,
        data,
    )

    return success_response(
        message="NGO profile updated successfully.",
        data=profile,
        status_code=200,
    )
