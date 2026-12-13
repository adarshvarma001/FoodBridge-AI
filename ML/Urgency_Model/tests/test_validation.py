"""Unit tests for donation input validation."""

import pytest

from src.config import FEATURES
from src.validation import validate_food_input


def test_valid_input(valid_input, allowed_categories):

    result = validate_food_input(
        valid_input,
        allowed_categories,
    )

    assert result["valid"] is True
    assert result["errors"] == []


@pytest.mark.parametrize("field", FEATURES)
def test_missing_required_fields(
    valid_input,
    allowed_categories,
    field,
):

    valid_input.pop(field)

    result = validate_food_input(
        valid_input,
        allowed_categories,
    )

    assert result["valid"] is False
    assert result["errors"]


@pytest.mark.parametrize(
    "field, value",
    [
        ("food_type", "unknown"),
        ("food_category", "unknown"),
        ("storage_condition", "unknown"),
        ("packaging_type", "unknown"),
        ("food_type", 123),
        ("quantity_kg", -5),
        ("quantity_kg", 0),
        ("quantity_kg", "10"),
        ("quantity_kg", None),
        ("quantity_kg", True),
        ("quantity_kg", float("nan")),
        ("quantity_kg", float("inf")),
        ("quantity_kg", float("-inf")),
        ("meal_count", 0),
        ("meal_count", -1),
        ("meal_count", 10.5),
        ("food_age_hours", -1),
        ("remaining_usable_hours", -1),
        ("pickup_deadline_hours", -1),
        ("preparation_hour", -1),
        ("preparation_hour", 24),
        ("preparation_hour", 12.5),
    ],
)
def test_invalid_field_values(
    valid_input,
    allowed_categories,
    field,
    value,
):

    valid_input[field] = value

    result = validate_food_input(
        valid_input,
        allowed_categories,
    )

    assert result["valid"] is False
    assert result["errors"]


@pytest.mark.parametrize(
    "data",
    [
        None,
        [],
        "invalid",
        123,
        True,
    ],
)
def test_invalid_input_types(
    data,
    allowed_categories,
):

    result = validate_food_input(
        data,
        allowed_categories,
    )

    assert result["valid"] is False


def test_unexpected_field(
    valid_input,
    allowed_categories,
):

    valid_input["urgency_score"] = 0.85

    result = validate_food_input(
        valid_input,
        allowed_categories,
    )

    assert result["valid"] is False


def test_pickup_deadline_exceeds_remaining_time(
    valid_input,
    allowed_categories,
):

    valid_input["remaining_usable_hours"] = 1
    valid_input["pickup_deadline_hours"] = 2

    result = validate_food_input(
        valid_input,
        allowed_categories,
    )

    assert result["valid"] is False


@pytest.mark.parametrize("hour", [0, 23])
def test_valid_preparation_hour_boundaries(
    valid_input,
    allowed_categories,
    hour,
):

    valid_input["preparation_hour"] = hour

    result = validate_food_input(
        valid_input,
        allowed_categories,
    )

    assert result["valid"] is True


def test_extremely_large_integer(
    valid_input,
    allowed_categories,
):

    valid_input["quantity_kg"] = 10 ** 400

    result = validate_food_input(
        valid_input,
        allowed_categories,
    )

    assert result["valid"] is False