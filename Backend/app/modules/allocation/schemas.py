"""Allocation request validation; resource ownership is enforced by services."""

from marshmallow import Schema, fields, validate

from app.models import AllocationStatus
from app.modules.allocation.geospatial import validate_search_radius
from app.modules.inventory.schemas import StrictInteger


class SearchRadius(fields.Field):
    def _deserialize(self, value, attr, data, **kwargs):
        return validate_search_radius(value)


class InitialAllocationSchema(Schema):
    radius_km = SearchRadius(load_default=10.0)
    candidate_limit = StrictInteger(
        load_default=20, validate=validate.Range(min=1, max=100)
    )


class AllocationQuerySchema(Schema):
    page = fields.Integer(load_default=1, validate=validate.Range(min=1))
    per_page = fields.Integer(load_default=20, validate=validate.Range(min=1, max=100))
    donation_id = fields.UUID()
    ngo_id = fields.UUID()
    status = fields.String(
        validate=validate.OneOf([status.value for status in AllocationStatus])
    )


class AllocationResponseSchema(Schema):
    """Responses accept no client-controlled status, identity or timestamp fields."""
