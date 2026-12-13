"""Validation schemas for donor management."""

from marshmallow import (
    Schema,
    ValidationError,
    fields,
    validate,
    validates_schema,
)


class UpdateDonorSchema(Schema):
    """Validate donor profile updates."""

    donor_type = fields.String(
        validate=validate.Length(min=1, max=30),
    )

    organization_name = fields.String(
        allow_none=True,
        validate=validate.Length(max=150),
    )

    @validates_schema
    def validate_update(self, data, **kwargs):

        if not data:
            raise ValidationError("At least one field must be provided.")

        if "donor_type" in data:
            data["donor_type"] = data["donor_type"].strip().lower()

            if not data["donor_type"]:
                raise ValidationError(
                    "Donor type cannot be empty.",
                    field_name="donor_type",
                )

        if "organization_name" in data and data["organization_name"] is not None:
            data["organization_name"] = data["organization_name"].strip() or None
