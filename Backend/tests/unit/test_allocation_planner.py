"""Pure single-NGO plans, conservation and separation from persisted reservations."""

from copy import deepcopy
from decimal import Decimal, getcontext
from uuid import UUID

import pytest

from app.core.exceptions import ConflictError, ValidationError
from app.modules.allocation.services import (
    calculate_allocation_quantity,
    calculate_remaining_item_supply,
    plan_donation_allocation,
    plan_ngo_allocation,
)

pytestmark = pytest.mark.unit


def test_multi_ngo_competition_rank_order_and_conservation():
    supply = donation_supply(food_item(1, 10, "3.33"))
    first = ngo_candidate(supply, demand=4, limit=4, number=201)
    second = ngo_candidate(supply, demand=10, number=202)
    second["rank"] = 2
    original = deepcopy((supply, first, second))
    result = plan_donation_allocation(supply, [second, first])
    assert [p["ngo_id"] for p in result["plans"]] == [first["ngo_id"], second["ngo_id"]]
    assert [p["planned_meals"] for p in result["plans"]] == [4, 6]
    assert [p["planned_quantity_kg"] for p in result["plans"]] == [
        Decimal("1.33"),
        Decimal("2.00"),
    ]
    assert result["planned_meals"] == 10 and result["planned_quantity_kg"] == Decimal(
        "3.33"
    )
    assert result["remaining_meals"] == 0 and result[
        "remaining_quantity_kg"
    ] == Decimal("0.00")
    assert (supply, first, second) == original
    assert result == plan_donation_allocation(supply, [first, second])


@pytest.mark.parametrize("empty", ["no-candidates", "incompatible", "exhausted"])
def test_multi_ngo_empty_results(empty):
    supply = donation_supply(
        food_item(
            1,
            3,
            "1.00",
            allocated_meals=3 if empty == "exhausted" else 0,
            allocated_quantity="1.00" if empty == "exhausted" else "0.00",
        )
    )
    candidates = (
        []
        if empty == "no-candidates"
        else [
            ngo_candidate(
                supply,
                categories=["non_vegetarian"] if empty == "incompatible" else None,
            )
        ]
    )
    result = plan_donation_allocation(supply, candidates)
    assert result["plans"] == [] and result["planned_meals"] == 0
    assert result["remaining_meals"] == supply["remaining_meals"]


def test_multi_ngo_duplicate_rejected_even_after_supply_exhausted():
    supply = donation_supply(food_item())
    first = ngo_candidate(supply)
    duplicate = {**first, "rank": 2}
    with pytest.raises(ConflictError):
        plan_donation_allocation(supply, [first, duplicate])


def test_multi_ngo_partial_allocation_reports_residuals_and_skips_empty_plans():
    supply = donation_supply(
        food_item(1, 10, "2.50"), food_item(2, 10, "2.50", "vegan")
    )
    first = ngo_candidate(supply, demand=5, categories=["vegetarian"], number=201)
    incompatible = ngo_candidate(supply, categories=["non_vegetarian"], number=202)
    incompatible["rank"] = 2
    result = plan_donation_allocation(supply, [first, incompatible])
    assert len(result["plans"]) == 1
    assert result["planned_meals"] == 5 and result["remaining_meals"] == 15
    assert result["planned_quantity_kg"] + result["remaining_quantity_kg"] == Decimal(
        "5.00"
    )


def food_item(
    number=1,
    meals=3,
    quantity="1.00",
    category="vegetarian",
    allocated_meals=0,
    allocated_quantity="0.00",
):
    return {
        "donation_item_id": str(UUID(int=number)),
        "food_type": "rice_based",
        "food_category": category,
        "usable_until": "2026-12-13T12:00:00+00:00",
        **calculate_remaining_item_supply(
            meals, Decimal(quantity), allocated_meals, Decimal(allocated_quantity)
        ),
    }


def donation_supply(*items):
    return {
        "donation_id": str(UUID(int=100)),
        "donation_status": "PRIORITIZED",
        "total_items": len(items),
        **{
            key: sum(
                (item[key] for item in items),
                Decimal("0.00") if key.endswith("_kg") else 0,
            )
            for key in (
                "original_meals",
                "original_quantity_kg",
                "allocated_meals",
                "allocated_quantity_kg",
                "remaining_meals",
                "remaining_quantity_kg",
            )
        },
        "usable_remaining_item_count": sum(
            item["has_usable_remaining_supply"] for item in items
        ),
        "has_residual_inconsistency": any(
            item["has_residual_inconsistency"] for item in items
        ),
        "eligibility_checked": False,
        "items": list(items),
    }


def ngo_candidate(supply, demand=100, limit=100, categories=None, number=200):
    if categories is None:
        categories = ["vegetarian", "vegan"]
    return {
        "ngo_id": str(UUID(int=number)),
        "rank": 1,
        "matching_score": 0.8,
        "distance_km": 2.5,
        "demand": {"effective_demand_meals": demand},
        "allocatable_meals": limit,
        "accepted_food_categories": categories,
        "compatibility": {
            "compatible_items": [
                {
                    "donation_item_id": item["donation_item_id"],
                    "food_type": item["food_type"],
                    "food_category": item["food_category"],
                    "meal_count": item["original_meals"],
                    "quantity_kg": format(item["original_quantity_kg"], ".2f"),
                }
                for item in supply["items"]
                if item["food_category"] in categories
            ]
        },
    }


@pytest.mark.parametrize(
    "meals,quantity,requested,expected",
    [
        (3, "1.00", 3, "1.00"),
        (3, "1.00", 1, "0.33"),
        (8, "2.05", 3, "0.76"),
        (0, "0.00", 0, "0.00"),
        (3, "1.00", 0, "0.00"),
        (100, "0.01", 1, "0.00"),
    ],
)
def test_proportional_quantity(meals, quantity, requested, expected):
    result = calculate_allocation_quantity(meals, Decimal(quantity), requested)
    assert result == Decimal(expected)
    assert isinstance(result, Decimal) and result.as_tuple().exponent == -2
    assert result <= Decimal(quantity)


@pytest.mark.parametrize(
    "meals,quantity,requested,error",
    [
        (True, "1.00", 1, ValidationError),
        (3, "1.00", True, ValidationError),
        (3.0, "1.00", 1, ValidationError),
        (3, "1.00", "1", ValidationError),
        (-1, "1.00", 0, ValidationError),
        (3, "1.00", -1, ValidationError),
        (3, "-0.01", 0, ValidationError),
        (3, "NaN", 0, ValidationError),
        (3, "Infinity", 1, ValidationError),
        (3, "0.001", 1, ValidationError),
        (3, True, 1, ValidationError),
        (3, None, 1, ValidationError),
        (3, "1.00", 4, ConflictError),
        (3, "0.00", 1, ConflictError),
        (0, "1.00", 1, ConflictError),
    ],
)
def test_invalid_quantity_requests(meals, quantity, requested, error):
    with pytest.raises(error):
        calculate_allocation_quantity(meals, quantity, requested)


def test_repeated_rounding_conserves_quantity_and_preserves_decimal_context():
    meals, quantity = 3, Decimal("1.00")
    context = getcontext().copy()
    slices = []
    for _ in range(3):
        piece = calculate_allocation_quantity(meals, quantity, 1)
        slices.append(piece)
        meals -= 1
        quantity -= piece
    assert slices == [Decimal("0.33"), Decimal("0.33"), Decimal("0.34")]
    assert sum(slices) == Decimal("1.00") and meals == 0 and quantity == 0
    assert (getcontext().prec, getcontext().rounding) == (
        context.prec,
        context.rounding,
    )
    assert calculate_allocation_quantity(
        10**40, Decimal("1.00"), 10**40 - 1
    ) == Decimal("0.99")


def test_full_item_is_a_computational_plan_not_an_allocation():
    supply = donation_supply(food_item())
    candidate = ngo_candidate(supply)
    plan = plan_ngo_allocation(supply, candidate)
    assert plan["planned_meals"] == 3 and plan["planned_quantity_kg"] == Decimal("1.00")
    assert plan["items"][0]["allocated_meals"] == 3
    assert plan["planned_item_count"] == 1 and plan["persisted"] is False
    assert "allocation_id" not in plan and "status" not in plan
    assert plan["updated_supply"]["donation_status"] == "PRIORITIZED"
    assert plan["updated_supply"]["allocated_meals"] == 0
    assert plan["updated_supply"]["planned_meals"] == 3
    assert plan["updated_supply"]["remaining_meals"] == 0


@pytest.mark.parametrize(
    "demand,limit,expected",
    [(2, 10, 2), (10, 2, 2), (0, 10, 0), (10, 0, 0), (100, 100, 3)],
)
def test_effective_demand_and_candidate_limit(demand, limit, expected):
    supply = donation_supply(food_item())
    plan = plan_ngo_allocation(
        supply, ngo_candidate(supply, demand=demand, limit=limit)
    )
    assert plan["planned_meals"] == expected
    assert plan["initial_effective_demand_meals"] == demand
    assert plan["initial_allocation_budget_meals"] == min(demand, limit)
    assert plan["remaining_effective_demand_meals"] == demand - expected
    assert plan["remaining_allocation_budget_meals"] == min(demand, limit) - expected


@pytest.mark.parametrize(
    "categories,expected",
    [(["vegetarian", "vegan"], 50), (["vegan"], 50), (["non_vegetarian"], 0)],
)
def test_multi_item_food_compatibility_and_shared_budget(categories, expected):
    supply = donation_supply(
        food_item(1, 20, "5.00"), food_item(2, 60, "15.00", "vegan")
    )
    plan = plan_ngo_allocation(
        supply, ngo_candidate(supply, demand=50, categories=categories)
    )
    assert plan["planned_meals"] == expected
    assert all(item["food_category"] in categories for item in plan["items"])
    if len(categories) == 2:
        assert [item["allocated_meals"] for item in plan["items"]] == [20, 30]
        assert [item["allocated_quantity_kg"] for item in plan["items"]] == [
            Decimal("5.00"),
            Decimal("7.50"),
        ]
        assert plan["planned_quantity_kg"] == Decimal("12.50")
        assert plan["updated_supply"]["remaining_meals"] == 30
        assert plan["updated_supply"]["remaining_quantity_kg"] == Decimal("7.50")
    elif not expected:
        assert plan["items"] == [] and plan["planned_item_count"] == 0
        assert plan["planned_quantity_kg"] == Decimal("0.00")


def test_actual_time_order_and_uuid_ties_do_not_mutate_inputs():
    first, second, early = food_item(1), food_item(2), food_item(3)
    first["usable_until"] = second["usable_until"] = "2026-12-13T03:00:00+00:00"
    early["usable_until"] = "2026-12-13T08:00:00+05:30"
    supply = donation_supply(second, first, early)
    candidate = ngo_candidate(supply)
    original = deepcopy((supply, candidate))
    plan = plan_ngo_allocation(supply, candidate)
    assert [item["donation_item_id"] for item in plan["items"]] == [
        str(UUID(int=i)) for i in (3, 1, 2)
    ]
    assert plan == plan_ngo_allocation(supply, candidate)
    assert (supply, candidate) == original
    plan["updated_supply"]["items"][0]["remaining_meals"] = 999
    assert (supply, candidate) == original


def test_existing_reservations_remain_separate_from_planned_quantities():
    supply = donation_supply(
        food_item(1, 100, "25.00", allocated_meals=40, allocated_quantity="10.00")
    )
    plan = plan_ngo_allocation(supply, ngo_candidate(supply))
    updated = plan["updated_supply"]
    assert plan["planned_meals"] == 60 and plan["planned_quantity_kg"] == Decimal(
        "15.00"
    )
    for record in (updated, updated["items"][0]):
        assert record["allocated_meals"] == 40 and record[
            "allocated_quantity_kg"
        ] == Decimal("10.00")
        assert record["planned_meals"] == 60 and record[
            "planned_quantity_kg"
        ] == Decimal("15.00")
        assert record["remaining_meals"] == 0 and record[
            "remaining_quantity_kg"
        ] == Decimal("0.00")


def test_zero_kilogram_slice_does_not_consume_budget():
    supply = donation_supply(food_item(1, 100, "0.01"), food_item(2, 10, "1.00"))
    plan = plan_ngo_allocation(supply, ngo_candidate(supply, demand=1, limit=1))
    assert plan["planned_meals"] == 1 and plan["planned_quantity_kg"] == Decimal("0.10")
    assert plan["items"][0]["donation_item_id"] == str(UUID(int=2))
    tiny = plan["updated_supply"]["items"][0]
    assert tiny["planned_meals"] == 0 and tiny["remaining_quantity_kg"] == Decimal(
        "0.01"
    )


@pytest.mark.parametrize(
    "allocated_meals,allocated_kg", [(100, "25.00"), (100, "24.99"), (99, "25.00")]
)
def test_exhausted_and_one_sided_residual_items_are_not_allocated(
    allocated_meals, allocated_kg
):
    supply = donation_supply(
        food_item(
            1,
            100,
            "25.00",
            allocated_meals=allocated_meals,
            allocated_quantity=allocated_kg,
        )
    )
    plan = plan_ngo_allocation(supply, ngo_candidate(supply))
    assert plan["items"] == [] and plan["planned_quantity_kg"] == Decimal("0.00")
    assert plan["updated_supply"]["remaining_meals"] == supply["remaining_meals"]
    assert (
        plan["updated_supply"]["remaining_quantity_kg"]
        == supply["remaining_quantity_kg"]
    )
    assert (
        plan["updated_supply"]["has_residual_inconsistency"]
        == supply["has_residual_inconsistency"]
    )


def test_empty_supply():
    supply = donation_supply()
    plan = plan_ngo_allocation(supply, ngo_candidate(supply))
    assert plan["items"] == [] and plan["planned_item_count"] == 0
    assert plan["updated_supply"]["planned_meals"] == 0
    assert plan["updated_supply"]["planned_quantity_kg"] == Decimal("0.00")


def test_repeated_planned_slices_conserve_supply_without_touching_persisted_totals():
    original = donation_supply(food_item())
    remaining = original
    quantities = []
    total_meals = 0
    for number in range(200, 204):
        plan = plan_ngo_allocation(
            remaining, ngo_candidate(remaining, demand=1, limit=1, number=number)
        )
        remaining = plan["updated_supply"]
        quantities.append(plan["planned_quantity_kg"])
        total_meals += plan["planned_meals"]
        assert total_meals + remaining["remaining_meals"] == original["original_meals"]
        assert (
            sum(quantities) + remaining["remaining_quantity_kg"]
            == original["original_quantity_kg"]
        )
        assert total_meals <= 3 and sum(quantities) <= Decimal("1.00")
        assert remaining["allocated_meals"] == 0 and remaining[
            "allocated_quantity_kg"
        ] == Decimal("0.00")
    assert quantities == [
        Decimal("0.33"),
        Decimal("0.33"),
        Decimal("0.34"),
        Decimal("0.00"),
    ]
    assert remaining["planned_meals"] == 3 and remaining[
        "planned_quantity_kg"
    ] == Decimal("1.00")
    assert original["remaining_quantity_kg"] == Decimal("1.00")


def test_conservation_includes_existing_reservations_and_accumulated_plans():
    original = donation_supply(
        food_item(1, 10, "3.33", allocated_meals=1, allocated_quantity="0.33")
    )
    remaining = original
    for number in range(200, 210):
        remaining = plan_ngo_allocation(
            remaining, ngo_candidate(remaining, demand=1, limit=1, number=number)
        )["updated_supply"]
        for record in (remaining, remaining["items"][0]):
            assert record["allocated_meals"] == 1
            assert record["allocated_quantity_kg"] == Decimal("0.33")
            assert (
                record["allocated_meals"]
                + record["planned_meals"]
                + record["remaining_meals"]
                == 10
            )
            assert record["allocated_quantity_kg"] + record[
                "planned_quantity_kg"
            ] + record["remaining_quantity_kg"] == Decimal("3.33")
    assert remaining["planned_meals"] == 9
    assert remaining["planned_quantity_kg"] == Decimal("3.00")
    assert remaining["remaining_meals"] == 0 and remaining[
        "remaining_quantity_kg"
    ] == Decimal("0.00")


@pytest.mark.parametrize(
    "field,value",
    [
        ("rank", 0),
        ("rank", True),
        ("matching_score", float("nan")),
        ("matching_score", 10**1000),
        ("distance_km", -1),
        ("distance_km", float("inf")),
        ("allocatable_meals", True),
        ("allocatable_meals", -1),
        ("ngo_id", "invalid"),
        ("accepted_food_categories", ["unknown"]),
    ],
)
def test_invalid_candidate_metadata(field, value):
    supply = donation_supply(food_item())
    candidate = ngo_candidate(supply)
    candidate[field] = value
    with pytest.raises(ValidationError):
        plan_ngo_allocation(supply, candidate)


@pytest.mark.parametrize("value", [True, -1, "10"])
def test_invalid_demand(value):
    supply = donation_supply(food_item())
    candidate = ngo_candidate(supply)
    candidate["demand"]["effective_demand_meals"] = value
    with pytest.raises(ValidationError):
        plan_ngo_allocation(supply, candidate)


@pytest.mark.parametrize(
    "change", ["unknown-id", "duplicate-id", "missing-id", "category", "food-type"]
)
def test_matching_item_identity_must_agree(change):
    supply = donation_supply(food_item())
    candidate = ngo_candidate(supply)
    entries = candidate["compatibility"]["compatible_items"]
    if change == "unknown-id":
        entries[0]["donation_item_id"] = str(UUID(int=999))
    elif change == "duplicate-id":
        entries.append(deepcopy(entries[0]))
    elif change == "missing-id":
        entries.clear()
    elif change == "category":
        entries[0]["food_category"] = "vegan"
    else:
        entries[0]["food_type"] = "packaged_food"
    with pytest.raises(ConflictError):
        plan_ngo_allocation(supply, candidate)


@pytest.mark.parametrize(
    "change,error",
    [
        ("remainder", ConflictError),
        ("totals", ConflictError),
        ("duplicate", ConflictError),
        ("naive-expiry", ValidationError),
        ("missing-field", ValidationError),
        ("inconsistent-plan", ConflictError),
    ],
)
def test_invalid_supply_accounting(change, error):
    supply = donation_supply(food_item())
    candidate = ngo_candidate(supply)
    if change == "remainder":
        supply["items"][0]["remaining_meals"] = 4
    elif change == "totals":
        supply["remaining_meals"] = 4
    elif change == "duplicate":
        supply["items"].append(deepcopy(supply["items"][0]))
    elif change == "naive-expiry":
        supply["items"][0]["usable_until"] = "2026-12-13T12:00:00"
    elif change == "missing-field":
        del supply["items"][0]["original_meals"]
    else:
        supply["items"][0]["planned_meals"] = 1
    original = deepcopy((supply, candidate))
    with pytest.raises(error):
        plan_ngo_allocation(supply, candidate)
    assert (supply, candidate) == original
