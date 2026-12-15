"""Dispatch and delivery actions authorized through the existing JWT contract."""

from flask import Blueprint, g, request
from marshmallow import Schema

from app.core.exceptions import ValidationError
from app.core.responses import success_response
from app.models import UserRole
from app.modules.allocation.routes import load_object
from app.modules.auth.decorators import roles_required
from app.modules.delivery import services
from app.modules.delivery.schemas import AssignmentSchema, DeliveryListSchema

delivery_bp = Blueprint("deliveries", __name__)
DISPATCH = (UserRole.DONOR, UserRole.ADMIN)
READ = (*DISPATCH, UserRole.NGO, UserRole.VOLUNTEER)


@delivery_bp.get("/allocations/<uuid:allocation_id>/candidates")
@roles_required(*DISPATCH)
def candidates(allocation_id):
    return success_response(
        "Volunteer candidates retrieved.",
        services.discover_volunteers(g.current_user, allocation_id),
    )


@delivery_bp.post("/allocations/<uuid:allocation_id>/assign")
@roles_required(*DISPATCH)
def assign(allocation_id):
    return _assign(allocation_id, False)


@delivery_bp.post("/allocations/<uuid:allocation_id>/reassign")
@roles_required(*DISPATCH)
def reassign(allocation_id):
    return _assign(allocation_id, True)


def _assign(allocation_id, reassigning):
    data = load_object(AssignmentSchema())
    result = services.assign_volunteer(
        g.current_user, allocation_id, data.get("volunteer_id"), reassign=reassigning
    )
    return success_response(
        "Dispatch evaluated.",
        result,
        status_code=201 if result["outcome"] == "ASSIGNED" and not reassigning else 200,
    )


@delivery_bp.get("")
@roles_required(*READ)
def listing():
    if any(len(request.args.getlist(key)) != 1 for key in request.args):
        raise ValidationError("Duplicate query parameters are not permitted.")
    return success_response(
        "Deliveries retrieved.",
        services.list_deliveries(
            g.current_user, **DeliveryListSchema().load(request.args.to_dict())
        ),
    )


@delivery_bp.get("/<uuid:task_id>")
@roles_required(*READ)
def detail(task_id):
    return success_response(
        "Delivery retrieved.", services.get_delivery(g.current_user, task_id)
    )


@delivery_bp.get("/<uuid:task_id>/events")
@roles_required(*READ)
def events(task_id):
    return success_response(
        "Delivery history retrieved.",
        services.get_delivery(g.current_user, task_id, events=True),
    )


def _update(task_id, action):
    load_object(Schema())
    return success_response(
        "Delivery updated.", services.update_delivery(g.current_user, task_id, action)
    )


@delivery_bp.post("/<uuid:task_id>/pickup")
@roles_required(UserRole.VOLUNTEER)
def pickup(task_id):
    return _update(task_id, "pickup")


@delivery_bp.post("/<uuid:task_id>/transit")
@roles_required(UserRole.VOLUNTEER)
def transit(task_id):
    return _update(task_id, "transit")


@delivery_bp.post("/<uuid:task_id>/deliver")
@roles_required(UserRole.VOLUNTEER)
def deliver(task_id):
    return _update(task_id, "deliver")


@delivery_bp.post("/<uuid:task_id>/confirm")
@roles_required(UserRole.NGO)
def confirm(task_id):
    return _update(task_id, "confirm")


@delivery_bp.post("/<uuid:task_id>/fail")
@roles_required(UserRole.VOLUNTEER, UserRole.ADMIN)
def fail(task_id):
    return _update(task_id, "fail")


@delivery_bp.post("/donations/<uuid:donation_id>/expire-pending")
@roles_required(*DISPATCH)
def expire_pending(donation_id):
    load_object(Schema())
    return success_response(
        "Pending reservations evaluated.",
        services.expire_pending_allocations(g.current_user, donation_id),
    )


@delivery_bp.get("/donations/<uuid:donation_id>/status")
@roles_required(*DISPATCH)
def donation_status(donation_id):
    result = services.logistics_status(g.current_user, donation_id)
    result.pop("next_allocation_id")
    return success_response("Donation logistics retrieved.", result)
