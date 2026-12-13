"""Verify both FoodBridge AI models inside the backend."""

import json
import math

from app.ml.loader import (
    NGO_PACKAGE_ROOT,
    get_ngo_demand_predictor,
    get_urgency_predictor,
)

passed = 0
failed = 0


def check(condition, message):
    global passed, failed

    if condition:
        passed += 1
        print(f"[PASS] {message}")
    else:
        failed += 1
        print(f"[FAIL] {message}")


def verify_urgency():
    print("\nURGENCY MODEL")
    print("=" * 50)

    predictor = get_urgency_predictor()

    check(
        predictor is get_urgency_predictor(),
        "Urgency predictor instance reused",
    )

    check(
        predictor.version == "foodbridge_urgency_v1_scaled",
        "Correct urgency model version",
    )

    check(
        len(predictor.features) == 10,
        "Ten urgency input features",
    )

    sample = {
        "food_type": "rice_based",
        "food_category": "vegetarian",
        "quantity_kg": 15.0,
        "meal_count": 50,
        "food_age_hours": 2.0,
        "storage_condition": "insulated",
        "remaining_usable_hours": 5.0,
        "pickup_deadline_hours": 2.0,
        "packaging_type": "covered_container",
        "preparation_hour": 12,
    }

    result = predictor.predict(sample)

    print(json.dumps(result, indent=4))

    check(
        result["success"] is True,
        "Valid urgency prediction completed",
    )

    check(
        result["eligibility_status"] == "ELIGIBLE",
        "Valid donation eligible",
    )

    check(
        result["urgency_level"] in {"HIGH", "MEDIUM", "LOW"},
        "Valid urgency class",
    )

    check(
        result["confidence"] is not None
        and 0 <= result["confidence"] <= 1,
        "Valid prediction confidence",
    )

    probabilities = result["probabilities"]

    check(
        isinstance(probabilities, dict)
        and set(probabilities) == {"HIGH", "MEDIUM", "LOW"}
        and abs(sum(probabilities.values()) - 1) < 0.00001,
        "Valid class probabilities",
    )

    expired = predictor.predict({
        **sample,
        "remaining_usable_hours": 0.0,
        "pickup_deadline_hours": 0.0,
    })

    check(
        expired["eligibility_status"] == "REJECTED"
        and expired["urgency_level"] is None,
        "Expired donation rejected",
    )

    review = predictor.predict({
        **sample,
        "remaining_usable_hours": 1.0,
        "pickup_deadline_hours": 0.8,
    })

    check(
        review["eligibility_status"] == "REVIEW"
        and review["urgency_level"] is None,
        "Insufficient delivery buffer requires review",
    )

    invalid = predictor.predict({
        **sample,
        "quantity_kg": -5.0,
    })

    check(
        invalid["eligibility_status"] == "REJECTED",
        "Invalid donation rejected",
    )

    batch = predictor.predict_batch([sample, sample])

    check(
        len(batch) == 2 and batch[0] == batch[1] == result,
        "Urgency batch predictions consistent",
    )


def verify_ngo_demand():
    print("\nNGO DEMAND MODEL")
    print("=" * 50)

    predictor = get_ngo_demand_predictor()

    check(
        predictor is get_ngo_demand_predictor(),
        "NGO predictor instance reused",
    )

    check(
        predictor.metadata["model_version"]
        == "foodbridge_ngo_demand_v1",
        "Correct NGO model version",
    )

    check(
        len(predictor.features) == 12,
        "Twelve NGO demand input features",
    )

    sample_path = (
        NGO_PACKAGE_ROOT
        / "tests"
        / "sample_inputs.json"
    )

    samples = json.loads(
        sample_path.read_text(encoding="utf-8")
    )

    check(
        len(samples) == 10,
        "Ten deployment samples loaded",
    )

    results = predictor.predict_batch(samples)

    check(
        len(results) == len(samples),
        "Correct batch prediction count",
    )

    for index, result in enumerate(results, start=1):
        value = result["predicted_meal_demand"]

        print(f"Sample {index}: {value:.2f} meals")

        check(
            math.isfinite(value)
            and value >= 0
            and result["status"] == "SUCCESS"
            and result["forecast_horizon_days"] == 1,
            f"NGO sample {index} valid prediction",
        )

    single = predictor.predict(samples[0])

    check(
        math.isclose(
            single["predicted_meal_demand"],
            results[0]["predicted_meal_demand"],
            rel_tol=1e-9,
            abs_tol=1e-9,
        ),
        "Single and batch predictions consistent",
    )

    try:
        predictor.predict_batch([])
    except ValueError:
        check(True, "Empty batch rejected")
    else:
        check(False, "Empty batch rejected")


def main():
    verify_urgency()
    verify_ngo_demand()

    print("\n" + "=" * 50)
    print("ML INTEGRATION VERIFICATION")
    print("=" * 50)

    print(f"Passed: {passed}")
    print(f"Failed: {failed}")
    print(f"Total: {passed + failed}")

    if failed == 0:
        print("STATUS: ML_SETUP_VERIFIED")
    else:
        print("STATUS: ML_SETUP_FAILED")
        raise SystemExit(1)


if __name__ == "__main__":
    main()