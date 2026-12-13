"""Request validation schemas for NGO inventory APIs."""

from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation

from marshmallow import (
    Schema,
    ValidationError,
    fields,
    validate,
    validates_schema,
)

MAX_INTEGER = 2_147_483_647
MAX_QUANTITY = Decimal("99999999.99")
MIN_QUANTITY = Decimal("0.01")

FOOD_CATEGORIES = (
    "bakery",
    "fruit",
    "non_vegetarian",
    "packaged",
    "vegan",
    "vegetarian",
)

INVENTORY_STATUSES = (
    "AVAILABLE",
    "CONSUMED",
    "EXPIRED",
)


class StrictInteger(fields.Integer):
    """Accept only actual JSON integers."""

    def _deserialize(self, value, attr, data, **kwargs):
        if type(value) is not int:
            raise ValidationError("Must be an integer.")

        return super()._deserialize(
            value,
            attr,
            data,
            **kwargs,
        )


class StrictQuantity(fields.Field):
    """Validate finite food quantities without silent rounding."""

    def _deserialize(self, value, attr, data, **kwargs):
        if type(value) not in (int, float, str, Decimal):
            raise ValidationError("Must be a valid decimal quantity.")

        try:
            quantity = Decimal(str(value))
        except (InvalidOperation, ValueError):
            raise ValidationError("Must be a valid decimal quantity.") from None

        if not quantity.is_finite():
            raise ValidationError("Quantity must be finite.")

        if quantity < 0 or quantity > MAX_QUANTITY:
            raise ValidationError("Quantity must be between 0 and 99999999.99.")

        rounded = quantity.quantize(Decimal("0.01"))

        if quantity != rounded:
            raise ValidationError("Quantity must have at most two decimal places.")

        return rounded


class InventoryExpiryField(fields.AwareDateTime):
    """Validate timezone-aware inventory expiry timestamps."""

    def _deserialize(self, value, attr, data, **kwargs):
        if not isinstance(value, str):
            raise ValidationError("Must be an ISO 8601 datetime string.")

        timestamp = super()._deserialize(
            value,
            attr,
            data,
            **kwargs,
        )

        try:
            return timestamp.astimezone(UTC)
        except (OverflowError, ValueError):
            raise ValidationError("Invalid expiry timestamp.") from None


def validate_future_expiry(value):
    """Require a future expiry timestamp."""

    if value <= datetime.now(UTC):
        raise ValidationError("Expiry timestamp must be in the future.")


def validate_stock_consistency(meals, quantity):
    """Require meals and weight to be consistent."""

    if (meals == 0) != (quantity == 0):
        raise ValidationError(
            "Meals and quantity must both be positive or both be zero."
        )


class InventoryAccessQuerySchema(Schema):
    """Validate optional NGO access identifier."""

    ngo_id = fields.UUID()


class CreateInventorySchema(Schema):
    """Validate creation of a food inventory batch."""

    food_category = fields.String(
        required=True,
        validate=validate.OneOf(FOOD_CATEGORIES),
    )

    available_meals = StrictInteger(
        required=True,
        validate=validate.Range(
            min=1,
            max=MAX_INTEGER,
        ),
    )

    quantity_kg = StrictQuantity(
        required=True,
        validate=validate.Range(
            min=MIN_QUANTITY,
            max=MAX_QUANTITY,
        ),
    )

    expires_at = InventoryExpiryField(
        required=True,
        validate=validate_future_expiry,
    )


class UpdateInventorySchema(Schema):
    """Validate corrections to an existing inventory batch."""

    food_category = fields.String(
        validate=validate.OneOf(FOOD_CATEGORIES),
    )

    available_meals = StrictInteger(
        validate=validate.Range(
            min=0,
            max=MAX_INTEGER,
        ),
    )

    quantity_kg = StrictQuantity()

    expires_at = InventoryExpiryField(
        validate=validate_future_expiry,
    )

    @validates_schema
    def validate_update(self, data, **kwargs):
        if not data:
            raise ValidationError("At least one update field is required.")

        if "available_meals" in data and "quantity_kg" in data:
            validate_stock_consistency(
                data["available_meals"],
                data["quantity_kg"],
            )


class ConsumeInventorySchema(Schema):
    """Validate consumption of available food stock."""

    consumed_meals = StrictInteger(
        required=True,
        validate=validate.Range(
            min=1,
            max=MAX_INTEGER,
        ),
    )

    consumed_quantity_kg = StrictQuantity(
        required=True,
        validate=validate.Range(
            min=MIN_QUANTITY,
            max=MAX_QUANTITY,
        ),
    )


class InventoryListQuerySchema(
    InventoryAccessQuerySchema,
):
    """Validate inventory list filters and pagination."""

    food_category = fields.String(
        validate=validate.OneOf(FOOD_CATEGORIES),
    )

    status = fields.String(
        validate=validate.OneOf(INVENTORY_STATUSES),
    )

    page = fields.Integer(
        load_default=1,
        validate=validate.Range(
            min=1,
            max=1_000_000,
        ),
    )

    per_page = fields.Integer(
        load_default=20,
        validate=validate.Range(
            min=1,
            max=100,
        ),
    )
