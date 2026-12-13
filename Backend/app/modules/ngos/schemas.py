"""Validation schemas for NGO management."""

from marshmallow import (
    Schema,
    ValidationError,
    fields,
    validate,
    validates_schema,
)

FOOD_CATEGORIES = (
    "bakery",
    "fruit",
    "non_vegetarian",
    "packaged",
    "vegan",
    "vegetarian",
)

MAX_INTEGER = 2147483647


class UpdateNGOSchema(Schema):
    """Validate NGO profile updates."""

    organization_name = fields.String(
        validate=validate.Length(min=2, max=150),
    )

    registration_number = fields.String(
        allow_none=True,
        validate=validate.Length(max=100),
    )

    ngo_type = fields.String(
        validate=validate.Length(min=1, max=50),
    )

    beneficiary_group = fields.String(
        validate=validate.Length(min=1, max=50),
    )

    daily_capacity_meals = fields.Integer(
        strict=True,
        validate=validate.Range(
            min=0,
            max=MAX_INTEGER,
        ),
    )

    current_beneficiaries = fields.Integer(
        strict=True,
        validate=validate.Range(
            min=0,
            max=MAX_INTEGER,
        ),
    )

    accepted_food_categories = fields.List(
        fields.String(
            validate=validate.OneOf(FOOD_CATEGORIES),
        ),
        validate=validate.Length(max=6),
    )

    @validates_schema
    def validate_update(self, data, **kwargs):

        if not data:
            raise ValidationError("At least one field must be provided.")

        text_fields = (
            "organization_name",
            "ngo_type",
            "beneficiary_group",
        )

        for field in text_fields:
            if field in data:
                data[field] = data[field].strip()

                min_length = 2 if field == "organization_name" else 1

                if len(data[field]) < min_length:
                    raise ValidationError(
                        f"{field} cannot be empty or too short.",
                        field_name=field,
                    )

        for field in ("ngo_type", "beneficiary_group"):
            if field in data:
                data[field] = data[field].lower()

        if "registration_number" in data and data["registration_number"] is not None:
            data["registration_number"] = data["registration_number"].strip() or None

        if "accepted_food_categories" in data:
            categories = data["accepted_food_categories"]

            if len(categories) != len(set(categories)):
                raise ValidationError(
                    "Duplicate food categories are not allowed.",
                    field_name="accepted_food_categories",
                )
