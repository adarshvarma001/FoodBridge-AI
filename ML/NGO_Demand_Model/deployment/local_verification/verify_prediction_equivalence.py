
import sys
import json
import math
import platform
import hashlib

from pathlib import Path
from datetime import datetime, timezone
from importlib.metadata import version


# ============================================================
# PROJECT CONFIGURATION
# ============================================================

VERIFICATION_DIR = Path(__file__).resolve().parent

PACKAGE_DIR = (
    VERIFICATION_DIR.parent
    / "foodbridge_ngo_demand_v1"
)

sys.path.insert(0, str(PACKAGE_DIR))

from src.predict import NGODemandPredictor


EXPECTED_MODEL_SHA256 = (
    "161f520b045b05a64fdd4a34f2b78b51a"
    "72d36de7e333417be60602d823e4ceb"
)

ABSOLUTE_TOLERANCE = 1e-6
RELATIVE_TOLERANCE = 1e-9


# ============================================================
# LOAD REFERENCE DATA
# ============================================================

with open(
    PACKAGE_DIR / "tests/sample_inputs.json",
    encoding="utf-8"
) as file:
    samples = json.load(file)

with open(
    PACKAGE_DIR / "reports/prediction_smoke_test.json",
    encoding="utf-8"
) as file:
    colab_prediction = json.load(file)


# ============================================================
# LOCAL PREDICTION
# ============================================================

predictor = NGODemandPredictor(
    package_root=PACKAGE_DIR
)

local_prediction = predictor.predict_with_allocation(
    samples[0],
    available_food_stock=100
)

print("=" * 75)
print("FOODBRIDGE AI - PREDICTION EQUIVALENCE")
print("=" * 75)

print("\nCOLAB REFERENCE OUTPUT")

print(json.dumps(
    colab_prediction,
    indent=4
))

print("\nLOCAL WINDOWS OUTPUT")

print(json.dumps(
    local_prediction,
    indent=4
))


# ============================================================
# COMPARE ALL OUTPUT FIELDS
# ============================================================

assert set(colab_prediction) == set(local_prediction), (
    "Prediction output schema mismatch."
)

comparison_results = []

print("\nFIELD-LEVEL COMPARISON")

for field, expected in colab_prediction.items():

    actual = local_prediction[field]

    if (
        isinstance(expected, (int, float))
        and not isinstance(expected, bool)
    ):

        assert isinstance(actual, (int, float))
        assert not isinstance(actual, bool)

        difference = abs(actual - expected)

        passed = math.isclose(
            actual,
            expected,
            rel_tol=RELATIVE_TOLERANCE,
            abs_tol=ABSOLUTE_TOLERANCE
        )

    else:

        difference = None

        passed = (
            type(actual) is type(expected)
            and actual == expected
        )

    comparison_results.append({
        "field": field,
        "colab_value": expected,
        "local_value": actual,
        "absolute_difference": difference,
        "passed": passed
    })

    status = "PASSED" if passed else "FAILED"

    print(f"{field}: {status}")


# ============================================================
# LOCAL BATCH VERIFICATION
# ============================================================

batch_predictions = predictor.predict_batch(samples)

assert len(batch_predictions) == len(samples)

batch_checks = []

for index, record in enumerate(samples):

    single = predictor.predict(record)

    batch = batch_predictions[index]

    passed = math.isclose(
        single["predicted_meal_demand"],
        batch["predicted_meal_demand"],
        rel_tol=RELATIVE_TOLERANCE,
        abs_tol=ABSOLUTE_TOLERANCE
    )

    batch_checks.append(passed)

    assert math.isfinite(
        batch["predicted_meal_demand"]
    )

    assert batch["predicted_meal_demand"] >= 0


# ============================================================
# MODEL INTEGRITY VERIFICATION
# ============================================================

model_path = (
    PACKAGE_DIR
    / "models"
    / "foodbridge_ngo_demand_model_v1.joblib"
)

actual_model_hash = hashlib.sha256(
    model_path.read_bytes()
).hexdigest()

model_integrity = (
    actual_model_hash == EXPECTED_MODEL_SHA256
)


# ============================================================
# FINAL VERIFICATION
# ============================================================

field_checks_passed = sum(
    result["passed"]
    for result in comparison_results
)

batch_checks_passed = sum(batch_checks)

overall_passed = (
    all(result["passed"] for result in comparison_results)
    and all(batch_checks)
    and model_integrity
)

dependencies = {
    package: version(package)
    for package in [
        "numpy",
        "pandas",
        "scipy",
        "scikit-learn",
        "lightgbm",
        "joblib",
        "threadpoolctl"
    ]
}

report = {
    "project": "FoodBridge AI",
    "stage": 8,
    "task": "8.8",
    "created_at": datetime.now(timezone.utc).isoformat(),
    "operating_system": platform.platform(),
    "python_version": platform.python_version(),
    "dependencies": dependencies,
    "absolute_tolerance": ABSOLUTE_TOLERANCE,
    "relative_tolerance": RELATIVE_TOLERANCE,
    "colab_prediction": colab_prediction,
    "local_prediction": local_prediction,
    "field_comparisons": comparison_results,
    "field_checks_passed": field_checks_passed,
    "field_checks_total": len(comparison_results),
    "batch_records_verified": batch_checks_passed,
    "batch_records_total": len(samples),
    "model_sha256": actual_model_hash,
    "model_integrity_verified": model_integrity,
    "prediction_equivalence_verified": overall_passed,
    "model_retrained": False,
    "production_ready": False
}

report_path = (
    VERIFICATION_DIR
    / "local_prediction_equivalence_report.json"
)

with open(
    report_path,
    "w",
    encoding="utf-8"
) as file:

    json.dump(
        report,
        file,
        indent=4,
        allow_nan=False
    )

print("\n" + "=" * 75)
print("FINAL VERIFICATION SUMMARY")
print("=" * 75)

print(
    f"Prediction fields verified: "
    f"{field_checks_passed}/{len(comparison_results)}"
)

print(
    f"Batch records verified: "
    f"{batch_checks_passed}/{len(samples)}"
)

print(f"Model integrity: {model_integrity}")

print(f"Prediction equivalence: {overall_passed}")

print(f"Report saved: {report_path}")

print("Model retrained: False")

assert overall_passed, (
    "Local prediction equivalence verification failed."
)

print("\nOVERALL STATUS: PREDICTION_EQUIVALENCE_VERIFIED")
