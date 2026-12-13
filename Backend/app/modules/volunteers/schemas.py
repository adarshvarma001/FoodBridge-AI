"""Validation schemas for volunteer management."""

import math

from marshmallow import (
    Schema,
    ValidationError,
    fields,
    validate,
    validates_schema,
)


class UpdateVolunteerSchema(Schema):
    """Validate volunteer vehicle information."""

    vehicle_type = fields.String(
        allow_none=True,
        validate=validate.Length(max=30),
    )

    vehicle_capacity_kg = fields.Decimal(
        places=2,
        as_string=False,
        validate=validate.Range(
            min=0,
            max=99999999.99,
        ),
    )

    @validates_schema
    def validate_update(self, data, **kwargs):

        if not data:
            raise ValidationError("At least one field must be provided.")

        if "vehicle_type" in data and data["vehicle_type"] is not None:
            data["vehicle_type"] = data["vehicle_type"].strip().lower() or None


class AvailabilitySchema(Schema):
    """Validate volunteer availability."""

    is_available = fields.Boolean(
        required=True,
        truthy={True},
        falsy={False},
    )


class VolunteerLocationSchema(Schema):
    """Validate volunteer geographical coordinates."""

    latitude = fields.Float(
        required=True,
        validate=validate.Range(min=-90, max=90),
    )

    longitude = fields.Float(
        required=True,
        validate=validate.Range(min=-180, max=180),
    )

    @validates_schema
    def validate_coordinates(self, data, **kwargs):

        for field in ("latitude", "longitude"):
            if not math.isfinite(data[field]):
                raise ValidationError(
                    "Coordinate must be a finite number.",
                    field_name=field,
                )
