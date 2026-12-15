"""Pure supply arithmetic: strict inputs, precise quantities and visible residuals."""

from decimal import Decimal

import pytest

from app.core.exceptions import ConflictError, ValidationError
from app.modules.allocation.services import calculate_remaining_item_supply

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "allocated_meals,allocated_kg,remaining_meals,remaining_kg,usable,inconsistent",
    [
        (0, "0", 100, "25.00", True, False),
        (40, "10.25", 60, "14.75", True, False),
        (100, "25", 0, "0.00", False, False),
        (100, "24.99", 0, "0.01", False, True),
        (99, "25", 1, "0.00", False, True),
    ],
)
def test_remaining_supply(
    allocated_meals, allocated_kg, remaining_meals, remaining_kg, usable, inconsistent
):
    result = calculate_remaining_item_supply(
        100, Decimal("25.00"), allocated_meals, Decimal(allocated_kg)
    )
    assert result == {
        "original_meals": 100,
        "original_quantity_kg": Decimal("25.00"),
        "allocated_meals": allocated_meals,
        "allocated_quantity_kg": Decimal(allocated_kg),
        "remaining_meals": remaining_meals,
        "remaining_quantity_kg": Decimal(remaining_kg),
        "has_usable_remaining_supply": usable,
        "has_residual_inconsistency": inconsistent,
    }
    assert all(
        isinstance(result[key], Decimal) and result[key].as_tuple().exponent == -2
        for key in (
            "original_quantity_kg",
            "allocated_quantity_kg",
            "remaining_quantity_kg",
        )
    )


@pytest.mark.parametrize("field", ["original_meals", "allocated_meals"])
@pytest.mark.parametrize("value", [True, False, 1.5, "1", None, -1])
def test_invalid_meals(field, value):
    inputs = {
        "original_meals": 100,
        "original_quantity_kg": Decimal(25),
        "allocated_meals": 0,
        "allocated_quantity_kg": Decimal(0),
    }
    inputs[field] = value
    with pytest.raises(ValidationError):
        calculate_remaining_item_supply(**inputs)


@pytest.mark.parametrize("field", ["original_quantity_kg", "allocated_quantity_kg"])
@pytest.mark.parametrize(
    "value",
    [
        True,
        None,
        "invalid",
        "NaN",
        "sNaN",
        "Infinity",
        "-Infinity",
        "-0.01",
        "0.001",
        "100000000.00",
    ],
)
def test_invalid_quantities(field, value):
    inputs = {
        "original_meals": 100,
        "original_quantity_kg": Decimal(25),
        "allocated_meals": 0,
        "allocated_quantity_kg": Decimal(0),
    }
    inputs[field] = value
    with pytest.raises(ValidationError):
        calculate_remaining_item_supply(**inputs)


@pytest.mark.parametrize("meals,quantity", [(0, "1"), (1, "0")])
def test_original_supply_must_be_positive(meals, quantity):
    with pytest.raises(ValidationError):
        calculate_remaining_item_supply(meals, quantity, 0, 0)


@pytest.mark.parametrize("meals,quantity", [(101, "20"), (50, "25.01")])
def test_over_allocation_is_not_clamped(meals, quantity):
    with pytest.raises(ConflictError):
        calculate_remaining_item_supply(100, "25", meals, quantity)


def test_decimal_precision_and_supported_numeric_inputs():
    result = calculate_remaining_item_supply(3, 0.3, 1, "0.100")
    assert result["remaining_quantity_kg"] == Decimal("0.20")
    assert result["remaining_quantity_kg"].as_tuple().exponent == -2
    assert calculate_remaining_item_supply(1, "99999999.99", 0, 0)[
        "remaining_quantity_kg"
    ] == Decimal("99999999.99")
