"""Initial allocation and assigned-NGO response API; delivery is outside Stage 7."""

from flask import Blueprint, g, request

from app.core.exceptions import ValidationError
from app.core.responses import success_response
from app.models import UserRole
from app.modules.allocation.schemas import (
    AllocationQuerySchema,
    AllocationResponseSchema,
    InitialAllocationSchema,
)
from app.modules.allocation.services import (
    allocate_donation,
    get_allocation,
    get_donation_allocations,
    list_allocations,
    respond_to_allocation,
)
from app.modules.auth.decorators import roles_required

allocation_bp = Blueprint("allocations", __name__)
read_roles = (UserRole.DONOR, UserRole.NGO, UserRole.ADMIN)


def load_object(schema):
    data = request.get_json() if request.data else {}
    if not isinstance(data, dict):
        raise ValidationError("Request body must be a JSON object.")
    if request.args:
        raise ValidationError("Query parameters are not supported for this operation.")
    return schema.load(data)


@allocation_bp.post("/donations/<uuid:donation_id>")
@roles_required(UserRole.DONOR)
def generate_allocations(donation_id):
    result = allocate_donation(
        g.current_user, donation_id, **load_object(InitialAllocationSchema())
    )
    return success_response(
        "Allocation completed.",
        result,
        status_code=201 if result["allocations"] else 200,
    )


@allocation_bp.get("/donations/<uuid:donation_id>")
@roles_required(*read_roles)
def donation_allocations(donation_id):
    if request.args:
        raise ValidationError("Query parameters are not supported for this operation.")
    return success_response(
        "Donation allocations retrieved.",
        get_donation_allocations(g.current_user, donation_id),
    )


@allocation_bp.get("")
@roles_required(*read_roles)
def allocation_list():
    if any(len(request.args.getlist(key)) != 1 for key in request.args):
        raise ValidationError("Duplicate query parameters are not permitted.")
    filters = AllocationQuerySchema().load(request.args.to_dict())
    return success_response(
        "Allocations retrieved.", list_allocations(g.current_user, filters)
    )


@allocation_bp.get("/<uuid:allocation_id>")
@roles_required(*read_roles)
def allocation_detail(allocation_id):
    if request.args:
        raise ValidationError("Query parameters are not supported for this operation.")
    return success_response(
        "Allocation retrieved.", get_allocation(g.current_user, allocation_id)
    )


@allocation_bp.post("/<uuid:allocation_id>/accept")
@roles_required(UserRole.NGO)
def accept_assignment(allocation_id):
    load_object(AllocationResponseSchema())
    return success_response(
        "Allocation accepted.",
        respond_to_allocation(g.current_user, allocation_id, accept=True),
    )


@allocation_bp.post("/<uuid:allocation_id>/reject")
@roles_required(UserRole.NGO)
def reject_assignment(allocation_id):
    load_object(AllocationResponseSchema())
    return success_response(
        "Allocation rejected.",
        respond_to_allocation(g.current_user, allocation_id, accept=False),
    )
