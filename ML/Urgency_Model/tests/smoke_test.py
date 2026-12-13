"""Smoke testing for FoodBridge AI urgency prediction."""

import json
import math

from src.predict import UrgencyPredictor
from src.config import TARGET_CLASSES


def main():

    predictor = UrgencyPredictor()

    # Previously verified donation input

    base_input = {
        "food_type": "mixed_meal",
        "food_category": "non_vegetarian",
        "quantity_kg": 18.67,
        "meal_count": 71,
        "food_age_hours": 1.64,
        "storage_condition": "refrigerated",
        "remaining_usable_hours": 10.36,
        "pickup_deadline_hours": 6.86,
        "packaging_type": "sealed",
        "preparation_hour": 19,
    }

    test_cases = [
        (
            "Normal donation",
            base_input.copy(),
            "ELIGIBLE",
            True,
        ),
        (
            "Expired donation",
            {
                **base_input,
                "remaining_usable_hours": 0,
                "pickup_deadline_hours": 0,
            },
            "REJECTED",
            False,
        ),
        (
            "Manual review required",
            {
                **base_input,
                "remaining_usable_hours": 2,
                "pickup_deadline_hours": 1.75,
            },
            "REVIEW",
            False,
        ),
        (
            "Invalid pickup deadline",
            {
                **base_input,
                "remaining_usable_hours": 0.25,
                "pickup_deadline_hours": 0.50,
            },
            "REJECTED",
            False,
        ),
        (
            "Invalid food quantity",
            {
                **base_input,
                "quantity_kg": -5,
            },
            "REJECTED",
            False,
        ),
        (
            "Invalid food type",
            {
                **base_input,
                "food_type": "unknown",
            },
            "REJECTED",
            False,
        ),
        (
            "Missing required field",
            {
                key: value
                for key, value in base_input.items()
                if key != "food_type"
            },
            "REJECTED",
            False,
        ),
        (
            "Unexpected input field",
            {
                **base_input,
                "urgency_score": 0.85,
            },
            "REJECTED",
            False,
        ),
        (
            "Invalid input type",
            None,
            "REJECTED",
            False,
        ),
    ]

    passed = 0
    failed = 0

    individual_results = []

    print("\n" + "=" * 70)
    print("FOODBRIDGE AI - PREDICTION SMOKE TEST")
    print("=" * 70)

    for name, data, expected_status, expected_success in test_cases:

        result = predictor.predict(data)

        individual_results.append(result)

        status_match = (
            result["eligibility_status"] == expected_status
        )

        success_match = (
            result["success"] == expected_success
        )

        eligibility_match = (
            result["eligible"] == expected_success
        )

        if expected_success:

            probabilities = result["probabilities"]

            prediction_valid = (
                result["urgency_level"] == "MEDIUM"
                and set(probabilities) == set(TARGET_CLASSES)
                and all(
                    0 <= value <= 1
                    for value in probabilities.values()
                )
                and math.isclose(
                    sum(probabilities.values()),
                    1.0,
                    abs_tol=0.00001,
                )
                and result["confidence"]
                == max(probabilities.values())
            )

        else:

            prediction_valid = (
                result["urgency_level"] is None
                and result["confidence"] is None
                and result["probabilities"] is None
            )

        # Verify strict JSON compatibility

        json_valid = True

        try:
            json.dumps(result, allow_nan=False)

        except (TypeError, ValueError):
            json_valid = False

        test_passed = all([
            status_match,
            success_match,
            eligibility_match,
            prediction_valid,
            json_valid,
        ])

        if test_passed:
            passed += 1
        else:
            failed += 1

        print(f"\nTest: {name}")
        print(f"Expected: {expected_status}")
        print(f"Actual: {result['eligibility_status']}")
        print(f"Prediction: {result['urgency_level']}")
        print(f"Result: {'PASS' if test_passed else 'FAIL'}")

    # ========================================================
    # BATCH PREDICTION TEST
    # ========================================================

    print("\n" + "=" * 70)
    print("BATCH PREDICTION TEST")
    print("=" * 70)

    batch_inputs = [
        data
        for _, data, _, _ in test_cases
    ]

    batch_results = predictor.predict_batch(batch_inputs)

    batch_passed = (
        len(batch_results) == len(test_cases)
        and batch_results == individual_results
    )

    if batch_passed:
        passed += 1
    else:
        failed += 1

    print("Batch records:", len(batch_inputs))
    print("Batch responses:", len(batch_results))
    print("Result:", "PASS" if batch_passed else "FAIL")

    # ========================================================
    # FINAL TEST SUMMARY
    # ========================================================

    total = passed + failed

    print("\n" + "=" * 70)
    print("FINAL SMOKE TEST SUMMARY")
    print("=" * 70)

    print("Total tests:", total)
    print("Passed:", passed)
    print("Failed:", failed)
    print(f"Success rate: {passed / total * 100:.2f}%")

    if failed:
        raise SystemExit(1)

    print("\nAll prediction smoke tests passed.")


if __name__ == "__main__":
    main()