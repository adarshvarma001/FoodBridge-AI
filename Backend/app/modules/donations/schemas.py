"""Validation schemas for surplus food donations."""

from datetime import UTC, datetime
from decimal import Decimal

from marshmallow import (
    Schema,
    ValidationError,
    fields,
    validate,
    validates_schema,
)

from app.modules.donations.models import DonationStatus

FOOD_TYPES = (
    "bread_bakery",
    "cooked_meal",
    "dairy_based",
    "fruits",
    "mixed_meal",
    "packaged_food",
    "rice_based",
    "vegetables",
)

FOOD_CATEGORIES = (
    "bakery",
    "fruit",
    "non_vegetarian",
    "packaged",
    "vegan",
    "vegetarian",
)

STORAGE_CONDITIONS = (
    "ambient",
    "frozen",
    "insulated",
    "refrigerated",
)

PACKAGING_TYPES = (
    "covered_container",
    "open_container",
    "sealed",
    "vacuum_packed",
)


class DonationItemSchema(Schema):
    """Validate individual donation food items."""

    food_type = fields.String(
        required=True,
        validate=validate.OneOf(FOOD_TYPES),
    )

    food_category = fields.String(
        required=True,
        validate=validate.OneOf(FOOD_CATEGORIES),
    )

    quantity_kg = fields.Decimal(
        required=True,
        places=2,
        validate=validate.Range(
            min=Decimal("0.01"),
            max=Decimal("99999999.99"),
        ),
    )

    meal_count = fields.Integer(
        required=True,
        strict=True,
        validate=validate.Range(
            min=1,
            max=2147483647,
        ),
    )

    prepared_at = fields.AwareDateTime(
        required=True,
    )

    usable_until = fields.AwareDateTime(
        required=True,
    )

    storage_condition = fields.String(
        required=True,
        validate=validate.OneOf(STORAGE_CONDITIONS),
    )

    packaging_type = fields.String(
        required=True,
        validate=validate.OneOf(PACKAGING_TYPES),
    )

    @validates_schema
    def validate_food_item(self, data, **kwargs):

        if data["usable_until"] <= data["prepared_at"]:
            raise ValidationError(
                "Expiry time must be after preparation time.",
                field_name="usable_until",
            )


class CreateDonationSchema(Schema):
    """Validate a complete donation request."""

    pickup_deadline = fields.AwareDateTime(
        required=True,
    )

    notes = fields.String(
        allow_none=True,
        validate=validate.Length(max=1000),
    )

    items = fields.List(
        fields.Nested(DonationItemSchema),
        required=True,
        validate=validate.Length(
            min=1,
            max=50,
        ),
    )

    @validates_schema
    def validate_donation(self, data, **kwargs):

        now = datetime.now(UTC)

        pickup_deadline = data["pickup_deadline"]

        if pickup_deadline <= now:
            raise ValidationError(
                "Pickup deadline must be in the future.",
                field_name="pickup_deadline",
            )

        item_errors = {}

        for index, item in enumerate(data["items"]):
            errors = {}

            if item["prepared_at"] > now:
                errors["prepared_at"] = ["Preparation time cannot be in the future."]

            if item["usable_until"] <= now:
                errors["usable_until"] = ["Expired food cannot be donated."]

            elif pickup_deadline >= item["usable_until"]:
                errors["usable_until"] = [
                    "Food must remain usable beyond the pickup deadline."
                ]

            if errors:
                item_errors[index] = errors

        if item_errors:
            raise ValidationError({"items": item_errors})

        if data.get("notes") is not None:
            data["notes"] = data["notes"].strip() or None


class DonationQuerySchema(Schema):
    """Validate donation listing query parameters."""

    status = fields.String(
        validate=validate.OneOf([status.value for status in DonationStatus]),
    )

    page = fields.Integer(
        load_default=1,
        validate=validate.Range(
            min=1,
            max=1000000,
        ),
    )

    per_page = fields.Integer(
        load_default=10,
        validate=validate.Range(
            min=1,
            max=100,
        ),
    )

    sort_order = fields.String(
        load_default="desc",
        validate=validate.OneOf(("asc", "desc")),
    )


class UpdateDonationSchema(Schema):
    """Validate partial updates to an existing donation."""

    pickup_deadline = fields.AwareDateTime()

    notes = fields.String(
        allow_none=True,
        validate=validate.Length(max=1000),
    )

    items = fields.List(
        fields.Nested(DonationItemSchema),
        validate=validate.Length(
            min=1,
            max=50,
        ),
    )

    @validates_schema
    def validate_update(self, data, **kwargs):

        if not data:
            raise ValidationError("At least one field must be provided.")

        if data.get("notes") is not None:
            data["notes"] = data["notes"].strip() or None
