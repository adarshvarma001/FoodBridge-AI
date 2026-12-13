"""Input validation for FoodBridge AI urgency predictions."""

import math

from numbers import Real

from src.config import (
    FEATURES,
    CATEGORICAL_FEATURES,
    NUMERICAL_FEATURES,
)


def extract_allowed_categories(pipeline):
    """Extract supported categories from the trained pipeline."""

    encoder = (
        pipeline.named_steps["preprocessor"]
        .named_transformers_["categorical"]
    )

    return {
        feature: categories.tolist()
        for feature, categories in zip(
            CATEGORICAL_FEATURES,
            encoder.categories_,
            strict=True,
        )
    }


def validate_food_input(data, allowed_categories):
    """Validate donation information before prediction."""

    errors = []

    if not isinstance(data, dict):
        return {
            "valid": False,
            "errors": ["Input must be a dictionary."],
        }

    # Required fields

    for feature in FEATURES:

        if feature not in data:
            errors.append(
                f"Missing required field: {feature}"
            )

    # Unexpected fields

    for feature in data:

        if feature not in FEATURES:
            errors.append(
                f"Unexpected field: {feature}"
            )

    # Categorical validation

    for feature, categories in allowed_categories.items():

        if feature not in data:
            continue

        value = data[feature]

        if not isinstance(value, str):

            errors.append(
                f"{feature} must be a string."
            )

        elif value not in categories:

            errors.append(
                f"Invalid {feature}: {value}. "
                f"Allowed values: {categories}"
            )

    # Numerical validation

    valid_numbers = {}

    for feature in NUMERICAL_FEATURES:

        if feature not in data:
            continue

        value = data[feature]

        if (
            isinstance(value, bool)
            or not isinstance(value, Real)
        ):

            errors.append(
                f"{feature} must be a number."
            )

            continue

        try:
            finite = math.isfinite(value)

        except (OverflowError, TypeError):
            finite = False

        if not finite:

            errors.append(
                f"{feature} must be finite."
            )

            continue

        valid_numbers[feature] = value

        if value < 0:

            errors.append(
                f"{feature} cannot be negative."
            )

    # Quantity validation

    if "quantity_kg" in valid_numbers:

        if valid_numbers["quantity_kg"] <= 0:

            errors.append(
                "quantity_kg must be greater than zero."
            )

    # Meal count validation

    if "meal_count" in valid_numbers:

        value = valid_numbers["meal_count"]

        if value < 1 or not float(value).is_integer():

            errors.append(
                "meal_count must be a positive integer."
            )

    # Preparation hour validation

    if "preparation_hour" in valid_numbers:

        value = valid_numbers["preparation_hour"]

        if (
            not 0 <= value <= 23
            or not float(value).is_integer()
        ):

            errors.append(
                "preparation_hour must be an integer "
                "between 0 and 23."
            )

    # Logical time consistency

    if (
        "remaining_usable_hours" in valid_numbers
        and "pickup_deadline_hours" in valid_numbers
    ):

        remaining = valid_numbers[
            "remaining_usable_hours"
        ]

        deadline = valid_numbers[
            "pickup_deadline_hours"
        ]

        if deadline > remaining:

            errors.append(
                "Pickup deadline cannot exceed "
                "remaining usable hours."
            )

    return {
        "valid": len(errors) == 0,
        "errors": errors,
    }