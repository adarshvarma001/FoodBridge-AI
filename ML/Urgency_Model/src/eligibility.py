"""Preliminary logistical eligibility checks for food donations."""

from src.config import ELIGIBILITY_CONFIG
from src.validation import validate_food_input


def check_food_eligibility(data, allowed_categories):
    """Evaluate preliminary redistribution eligibility."""

    validation = validate_food_input(
        data,
        allowed_categories,
    )

    # Reject invalid input

    if not validation["valid"]:
        return {
            "eligible": False,
            "status": "REJECTED",
            "reason": "Invalid food donation input.",
            "errors": validation["errors"],
            "warnings": [],
            "delivery_time_available": None,
        }

    remaining = data["remaining_usable_hours"]
    deadline = data["pickup_deadline_hours"]

    warnings = []

    # Check reported expiry

    if remaining <= 0:
        return {
            "eligible": False,
            "status": "REJECTED",
            "reason": "Food has no remaining usable time.",
            "errors": [
                "Reported usable time has expired."
            ],
            "warnings": [],
            "delivery_time_available": 0.0,
        }

    # Calculate available delivery time

    delivery_time_available = remaining - deadline

    # Zero pickup window requires manual assessment

    if deadline == 0:
        warnings.append(
            "Pickup deadline has been reached. "
            "Immediate manual assessment required."
        )

    # Check minimum remaining usable time

    if remaining < ELIGIBILITY_CONFIG[
        "minimum_remaining_hours"
    ]:
        warnings.append(
            "Very limited remaining usable time."
        )

    # Check delivery buffer

    if delivery_time_available < ELIGIBILITY_CONFIG[
        "delivery_buffer_hours"
    ]:
        warnings.append(
            "Insufficient delivery time buffer."
        )

    # Manual review

    if warnings:
        return {
            "eligible": False,
            "status": "REVIEW",
            "reason": "Manual assessment required.",
            "errors": [],
            "warnings": warnings,
            "delivery_time_available": round(
                float(delivery_time_available), 2
            ),
        }

    # Preliminary eligibility passed

    return {
        "eligible": True,
        "status": "ELIGIBLE",
        "reason": "Preliminary time checks passed.",
        "errors": [],
        "warnings": [],
        "delivery_time_available": round(
            float(delivery_time_available), 2
        ),
    }