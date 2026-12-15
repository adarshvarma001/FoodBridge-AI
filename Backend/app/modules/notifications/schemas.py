"""Notification query validation."""

from marshmallow import Schema, fields, validate

from app.modules.notifications.events import EVENTS


class NotificationQuerySchema(Schema):
    page = fields.Integer(load_default=1, validate=validate.Range(min=1, max=100000))
    per_page = fields.Integer(load_default=20, validate=validate.Range(min=1, max=100))
    is_read = fields.Boolean()
    notification_type = fields.String(validate=validate.OneOf(sorted(EVENTS)))
