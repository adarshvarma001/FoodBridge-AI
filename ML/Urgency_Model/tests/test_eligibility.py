"""Unit tests for preliminary food eligibility."""

import pytest

from src.eligibility import check_food_eligibility


@pytest.mark.parametrize(
    "remaining, deadline, expected_status",
    [
        (10, 3, "ELIGIBLE"),
        (0, 0, "REJECTED"),
        (-1, 0, "REJECTED"),
        (0.25, 0.50, "REJECTED"),
        (0.25, 0.10, "REVIEW"),
        (2, 1.75, "REVIEW"),
        (5, 2, "ELIGIBLE"),
        (96, 48, "ELIGIBLE"),
        (1, 0.50, "ELIGIBLE"),
        (2, 2, "REVIEW"),
        (10, 0, "REVIEW"),
        (0.50, 0.10, "REVIEW"),
        (1.01, 0.50, "ELIGIBLE"),
        (0.99, 0.50, "REVIEW"),
    ],
)
def test_eligibility_scenarios(
    valid_input,
    allowed_categories,
    remaining,
    deadline,
    expected_status,
):

    valid_input["remaining_usable_hours"] = remaining
    valid_input["pickup_deadline_hours"] = deadline

    result = check_food_eligibility(
        valid_input,
        allowed_categories,
    )

    assert result["status"] == expected_status

    assert result["eligible"] == (
        expected_status == "ELIGIBLE"
    )


def test_invalid_quantity(
    valid_input,
    allowed_categories,
):

    valid_input["quantity_kg"] = -10

    result = check_food_eligibility(
        valid_input,
        allowed_categories,
    )

    assert result["status"] == "REJECTED"
    assert result["errors"]


def test_invalid_storage(
    valid_input,
    allowed_categories,
):

    valid_input["storage_condition"] = "unknown"

    result = check_food_eligibility(
        valid_input,
        allowed_categories,
    )

    assert result["status"] == "REJECTED"


def test_delivery_time_calculation(
    valid_input,
    allowed_categories,
):

    valid_input["remaining_usable_hours"] = 10
    valid_input["pickup_deadline_hours"] = 3

    result = check_food_eligibility(
        valid_input,
        allowed_categories,
    )

    assert result["delivery_time_available"] == 7.0


def test_review_contains_warnings(
    valid_input,
    allowed_categories,
):

    valid_input["remaining_usable_hours"] = 2
    valid_input["pickup_deadline_hours"] = 1.75

    result = check_food_eligibility(
        valid_input,
        allowed_categories,
    )

    assert result["status"] == "REVIEW"
    assert result["warnings"]
    assert result["errors"] == []


def test_expired_donation_contains_errors(
    valid_input,
    allowed_categories,
):

    valid_input["remaining_usable_hours"] = 0
    valid_input["pickup_deadline_hours"] = 0

    result = check_food_eligibility(
        valid_input,
        allowed_categories,
    )

    assert result["status"] == "REJECTED"
    assert result["errors"]