"""REST API routes for NGO inventory management."""

from flask import Blueprint, g, request

from app.core.exceptions import ValidationError
from app.core.responses import success_response
from app.models import UserRole
from app.modules.auth.decorators import roles_required
from app.modules.inventory.schemas import (
    InventoryAccessQuerySchema,
    InventoryListQuerySchema,
)
from app.modules.inventory.services import (
    consume_inventory,
    create_inventory,
    get_inventory,
    get_inventory_summary,
    list_inventory,
    update_inventory,
)

inventory_bp = Blueprint("inventory", __name__)

access_query_schema = InventoryAccessQuerySchema()
list_query_schema = InventoryListQuerySchema()


def load_inventory_query(schema):
    """Validate inventory query parameters."""

    for key in request.args:
        if len(request.args.getlist(key)) > 1:
            raise ValidationError(f"Duplicate query parameter: {key}.")

    return schema.load(request.args.to_dict())


def load_inventory_json():
    """Require a JSON object as the request body."""

    data = request.get_json()

    if not isinstance(data, dict):
        raise ValidationError("Request body must be a JSON object.")

    return data


@inventory_bp.post("")
@roles_required(UserRole.NGO)
def create_inventory_batch():
    """Create an inventory batch."""

    filters = load_inventory_query(access_query_schema)

    data = load_inventory_json()

    result = create_inventory(
        g.current_user,
        data,
        ngo_id=filters.get("ngo_id"),
    )

    return success_response(
        message="Inventory batch created successfully.",
        data=result,
        status_code=201,
    )


@inventory_bp.get("")
@roles_required(UserRole.NGO, UserRole.ADMIN)
def inventory_list():
    """Retrieve paginated inventory batches."""

    filters = load_inventory_query(list_query_schema)

    result = list_inventory(
        g.current_user,
        filters,
    )

    return success_response(
        message="Inventory retrieved successfully.",
        data=result,
        status_code=200,
    )


@inventory_bp.get("/summary")
@roles_required(UserRole.NGO, UserRole.ADMIN)
def inventory_summary():
    """Retrieve available inventory totals."""

    filters = load_inventory_query(access_query_schema)

    result = get_inventory_summary(
        g.current_user,
        ngo_id=filters.get("ngo_id"),
    )

    return success_response(
        message="Inventory summary retrieved successfully.",
        data=result,
        status_code=200,
    )


@inventory_bp.get("/<uuid:inventory_id>")
@roles_required(UserRole.NGO, UserRole.ADMIN)
def inventory_detail(inventory_id):
    """Retrieve an individual inventory batch."""

    filters = load_inventory_query(access_query_schema)

    result = get_inventory(
        g.current_user,
        inventory_id,
        ngo_id=filters.get("ngo_id"),
    )

    return success_response(
        message="Inventory batch retrieved successfully.",
        data=result,
        status_code=200,
    )


@inventory_bp.patch("/<uuid:inventory_id>")
@roles_required(UserRole.NGO)
def modify_inventory_batch(inventory_id):
    """Correct an available inventory batch."""

    filters = load_inventory_query(access_query_schema)

    data = load_inventory_json()

    result = update_inventory(
        g.current_user,
        inventory_id,
        data,
        ngo_id=filters.get("ngo_id"),
    )

    return success_response(
        message="Inventory batch updated successfully.",
        data=result,
        status_code=200,
    )


@inventory_bp.post("/<uuid:inventory_id>/consume")
@roles_required(UserRole.NGO)
def consume_inventory_batch(inventory_id):
    """Record food consumption."""

    filters = load_inventory_query(access_query_schema)

    data = load_inventory_json()

    result = consume_inventory(
        g.current_user,
        inventory_id,
        data,
        ngo_id=filters.get("ngo_id"),
    )

    return success_response(
        message="Inventory consumption recorded successfully.",
        data=result,
        status_code=200,
    )
