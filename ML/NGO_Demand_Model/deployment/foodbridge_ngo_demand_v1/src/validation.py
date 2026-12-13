import math
from numbers import Real, Integral
from collections.abc import Mapping


def validate_input(record, metadata):

    if not isinstance(record, Mapping):

        raise ValueError(
            "Input must be a mapping."
        )

    expected = set(metadata["input_features"])
    received = set(record)

    missing = expected - received
    unexpected = received - expected

    if missing:

        raise ValueError(
            f"Missing features: {sorted(missing)}"
        )

    if unexpected:

        raise ValueError(
            f"Unexpected features: {sorted(unexpected)}"
        )

    validated = {}

    categories = metadata["category_vocabulary"]

    integer_features = {
        "daily_capacity_meals",
        "current_beneficiaries",
        "previous_day_demand",
        "day_of_week",
        "month",
        "is_weekend",
        "is_holiday"
    }

    for feature in metadata["input_features"]:

        value = record[feature]

        if feature in categories:

            if (
                not isinstance(value, str)
                or value not in categories[feature]
            ):

                raise ValueError(
                    f"Unsupported category for {feature}: "
                    f"{value}"
                )

            validated[feature] = value

            continue

        if isinstance(value, bool):

            raise ValueError(
                f"{feature} must be numeric, not boolean."
            )

        if not isinstance(value, Real):

            raise ValueError(
                f"{feature} must be numeric."
            )

        if not math.isfinite(float(value)):

            raise ValueError(
                f"{feature} must be finite."
            )

        if value < 0:

            raise ValueError(
                f"{feature} cannot be negative."
            )

        if feature in integer_features:

            if not isinstance(value, Integral) and not float(value).is_integer():

                raise ValueError(
                    f"{feature} must be an integer."
                )

            value = int(value)

        else:

            value = float(value)

        validated[feature] = value

    if not 0 <= validated["day_of_week"] <= 6:

        raise ValueError(
            "day_of_week must be between 0 and 6."
        )

    if not 1 <= validated["month"] <= 12:

        raise ValueError(
            "month must be between 1 and 12."
        )

    for feature in ["is_weekend", "is_holiday"]:

        if validated[feature] not in (0, 1):

            raise ValueError(
                f"{feature} must be 0 or 1."
            )

    expected_weekend = int(
        validated["day_of_week"] >= 5
    )

    if validated["is_weekend"] != expected_weekend:

        raise ValueError(
            "is_weekend is inconsistent with day_of_week."
        )

    return validated
