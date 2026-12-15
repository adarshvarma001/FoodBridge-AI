"""Authenticated, personal inbox API."""

from flask import Blueprint, g, request
from marshmallow import Schema

from app.core.exceptions import ValidationError
from app.core.responses import success_response
from app.modules.allocation.routes import load_object
from app.modules.auth.decorators import authenticated_required
from app.modules.notifications import services
from app.modules.notifications.schemas import NotificationQuerySchema

notifications_bp = Blueprint("notifications", __name__)


@notifications_bp.get("")
@authenticated_required
def inbox():
    if any(len(request.args.getlist(key)) != 1 for key in request.args):
        raise ValidationError("Duplicate query parameters are not permitted.")
    filters = NotificationQuerySchema().load(request.args.to_dict())
    return success_response(
        "Notifications retrieved.",
        services.list_notifications(g.current_user.id, filters),
    )


@notifications_bp.get("/unread-count")
@authenticated_required
def unread_count():
    return success_response(
        "Unread count retrieved.",
        {"unread_count": services.count_unread(g.current_user.id)},
    )


@notifications_bp.get("/<uuid:notification_id>")
@authenticated_required
def detail(notification_id):
    return success_response(
        "Notification retrieved.",
        services.get_notification(g.current_user.id, notification_id),
    )


@notifications_bp.patch("/<uuid:notification_id>/read")
@authenticated_required
def mark_read(notification_id):
    load_object(Schema())
    return success_response(
        "Notification marked read.",
        services.mark_notification_read(g.current_user.id, notification_id),
    )


@notifications_bp.patch("/read-all")
@authenticated_required
def read_all():
    load_object(Schema())
    return success_response(
        "Notifications marked read.",
        {"updated_count": services.mark_all_notifications_read(g.current_user.id)},
    )
