"""Request validation for delivery endpoints."""

from marshmallow import Schema, fields, validate

from app.modules.delivery.models import DELIVERY_STATUSES


class AssignmentSchema(Schema):
    volunteer_id = fields.UUID()


class DeliveryListSchema(Schema):
    page = fields.Integer(load_default=1, validate=validate.Range(min=1, max=100000))
    per_page = fields.Integer(load_default=20, validate=validate.Range(min=1, max=100))
    status = fields.String(validate=validate.OneOf(DELIVERY_STATUSES))
    active = fields.Boolean()
    donation_id = fields.UUID()
    allocation_id = fields.UUID()
