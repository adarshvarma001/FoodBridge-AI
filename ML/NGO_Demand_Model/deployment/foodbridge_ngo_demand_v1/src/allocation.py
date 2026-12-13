import math
from numbers import Real


def calculate_allocation(
    predicted_demand,
    available_food_stock,
    daily_capacity_meals
):

    values = {
        "predicted_demand": predicted_demand,
        "available_food_stock": available_food_stock,
        "daily_capacity_meals": daily_capacity_meals
    }

    for name, value in values.items():

        if (
            isinstance(value, bool)
            or not isinstance(value, Real)
            or not math.isfinite(float(value))
            or value < 0
        ):

            raise ValueError(
                f"{name} must be finite and nonnegative."
            )

    demand = float(predicted_demand)
    stock = float(available_food_stock)
    capacity = float(daily_capacity_meals)

    unmet_demand = max(
        0.0,
        demand - stock
    )

    allocatable_demand = max(
        0.0,
        min(demand, capacity) - stock
    )

    beyond_capacity = max(
        0.0,
        demand - capacity
    )

    remaining_unmet_after_allocation = max(
        0.0,
        unmet_demand - allocatable_demand
    )

    return {

        "predicted_gross_demand":
            demand,

        "available_food_stock":
            stock,

        "daily_capacity_meals":
            capacity,

        "unmet_demand":
            unmet_demand,

        "recommended_additional_meals":
            allocatable_demand,

        "demand_beyond_capacity":
            beyond_capacity,

        "remaining_unmet_after_allocation":
            remaining_unmet_after_allocation
    }
