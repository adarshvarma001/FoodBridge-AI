"""Validation schemas for location management."""

import math

from marshmallow import (
    Schema,
    ValidationError,
    fields,
    validate,
    validates_schema,
)


class AddressSchema(Schema):
    """Validate a complete address."""

    city_id = fields.UUID(required=True)

    address_line = fields.String(
        required=True,
        validate=validate.Length(min=5, max=500),
    )

    postal_code = fields.String(
        allow_none=True,
        validate=validate.Length(max=10),
    )

    latitude = fields.Float(
        required=True,
        validate=validate.Range(min=-90, max=90),
    )

    longitude = fields.Float(
        required=True,
        validate=validate.Range(min=-180, max=180),
    )

    @validates_schema
    def validate_address(self, data, **kwargs):

        if "address_line" in data:
            data["address_line"] = data["address_line"].strip()

            if len(data["address_line"]) < 5:
                raise ValidationError(
                    "Address must contain at least 5 characters.",
                    field_name="address_line",
                )

        if "postal_code" in data and data["postal_code"] is not None:
            data["postal_code"] = data["postal_code"].strip() or None

        for field in ("latitude", "longitude"):
            if field in data and not math.isfinite(data[field]):
                raise ValidationError(
                    "Coordinate must be a finite number.",
                    field_name=field,
                )


class UpdateAddressSchema(AddressSchema):
    """Validate partial address updates."""

    city_id = fields.UUID()

    address_line = fields.String(
        validate=validate.Length(min=5, max=500),
    )

    latitude = fields.Float(
        validate=validate.Range(min=-90, max=90),
    )

    longitude = fields.Float(
        validate=validate.Range(min=-180, max=180),
    )

    @validates_schema
    def validate_update(self, data, **kwargs):

        if not data:
            raise ValidationError("At least one field must be provided.")

        if ("latitude" in data) != ("longitude" in data):
            raise ValidationError("Latitude and longitude must be provided together.")

        if "city_id" in data and "latitude" not in data:
            raise ValidationError("Coordinates are required when changing the city.")
