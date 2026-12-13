"""Validation schemas for administrator operations."""

from marshmallow import Schema, ValidationError, fields


class StrictBoolean(fields.Boolean):
    """Accept only actual JSON boolean values."""

    def _deserialize(self, value, attr, data, **kwargs):

        if not isinstance(value, bool):
            raise ValidationError("Value must be true or false.")

        return value


class VerifyProfileSchema(Schema):
    """Validate administrator verification requests."""

    is_verified = StrictBoolean(required=True)
