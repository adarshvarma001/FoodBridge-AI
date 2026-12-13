
import sys
import json
import math

from pathlib import Path
from datetime import datetime, timezone


# ============================================================
# PROJECT CONFIGURATION
# ============================================================

VERIFICATION_DIR = Path(__file__).resolve().parent

DEPLOYMENT_DIR = VERIFICATION_DIR.parent

PACKAGE_DIR = (
    DEPLOYMENT_DIR
    / "foodbridge_ngo_demand_v1"
)

sys.path.insert(0, str(DEPLOYMENT_DIR))

from foodbridge_ngo_demand_v1.src.predict import (
    NGODemandPredictor
)


# ============================================================
# INITIALIZE MODEL
# ============================================================

predictor = NGODemandPredictor(
    package_root=PACKAGE_DIR
)

with open(
    PACKAGE_DIR / "tests/sample_inputs.json",
    encoding="utf-8"
) as file:
    samples = json.load(file)

sample = samples[0]

checks = {}

print("=" * 75)
print("FOODBRIDGE AI - BACKEND INTERFACE VERIFICATION")
print("=" * 75)


# ============================================================
# CHECK 1: EXTERNAL MODEL IMPORT
# ============================================================

checks["external_model_import"] = True


# ============================================================
# CHECK 2: MODEL INITIALIZATION
# ============================================================

checks["model_initialization"] = (
    predictor is not None
)


# ============================================================
# CHECK 3: SINGLE PREDICTION
# ============================================================

single = predictor.predict(sample)

checks["single_prediction"] = (
    single["status"] == "SUCCESS"
    and math.isfinite(single["predicted_meal_demand"])
    and single["predicted_meal_demand"] >= 0
)


# ============================================================
# CHECK 4: BATCH PREDICTION
# ============================================================

batch = predictor.predict_batch(samples)

checks["batch_prediction"] = (
    len(batch) == len(samples)
    and all(
        result["status"] == "SUCCESS"
        and math.isfinite(result["predicted_meal_demand"])
        and result["predicted_meal_demand"] >= 0
        for result in batch
    )
)


# ============================================================
# CHECK 5: ALLOCATION INTERFACE
# ============================================================

allocation = predictor.predict_with_allocation(
    sample,
    available_food_stock=100
)

checks["allocation_interface"] = (
    allocation["recommended_additional_meals"] >= 0
    and allocation["recommended_additional_meals"]
    <= max(
        0,
        allocation["daily_capacity_meals"]
        - allocation["available_food_stock"]
    )
    and allocation["recommended_additional_meals"]
    <= allocation["unmet_demand"]
)


# ============================================================
# CHECK 6: JSON SERIALIZATION
# ============================================================

try:

    json.dumps(single, allow_nan=False)
    json.dumps(batch, allow_nan=False)
    json.dumps(allocation, allow_nan=False)

    checks["json_serialization"] = True

except (TypeError, ValueError):

    checks["json_serialization"] = False


# ============================================================
# CHECK 7: INVALID REQUEST HANDLING
# ============================================================

invalid_sample = sample.copy()

invalid_sample.pop("city")

try:

    predictor.predict(invalid_sample)

    checks["invalid_request_handling"] = False

except ValueError:

    checks["invalid_request_handling"] = True


# ============================================================
# CHECK 8: INVALID STOCK HANDLING
# ============================================================

try:

    predictor.predict_with_allocation(
        sample,
        available_food_stock=-100
    )

    checks["invalid_stock_handling"] = False

except ValueError:

    checks["invalid_stock_handling"] = True


# ============================================================
# CHECK 9: MODEL REUSABILITY
# ============================================================

second_prediction = predictor.predict(sample)

checks["model_reusability"] = (
    math.isclose(
        single["predicted_meal_demand"],
        second_prediction["predicted_meal_demand"],
        rel_tol=1e-9,
        abs_tol=1e-6
    )
)


# ============================================================
# CHECK 10: RESPONSE CONTRACT
# ============================================================

expected_fields = {
    "predicted_meal_demand",
    "model_version",
    "forecast_horizon_days",
    "status"
}

checks["response_contract"] = (
    set(single) == expected_fields
    and single["forecast_horizon_days"] == 1
    and single["model_version"] == "foodbridge_ngo_demand_v1"
)


# ============================================================
# FINAL REPORT
# ============================================================

passed = sum(checks.values())

total = len(checks)

overall_passed = all(checks.values())

print("\nBACKEND INTERFACE CHECKS")

for name, result in checks.items():

    status = "PASSED" if result else "FAILED"

    print(f"{name}: {status}")

report = {
    "project": "FoodBridge AI",
    "stage": 8,
    "task": "8.9",
    "created_at": datetime.now(timezone.utc).isoformat(),
    "checks": checks,
    "checks_passed": passed,
    "checks_total": total,
    "backend_interface_verified": overall_passed,
    "single_prediction_example": single,
    "allocation_example": allocation,
    "actual_backend_implemented": False,
    "combined_model_integration_verified": False,
    "model_retrained": False,
    "production_ready": False
}

report_path = (
    VERIFICATION_DIR
    / "backend_interface_verification_report.json"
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
print("FINAL BACKEND INTERFACE SUMMARY")
print("=" * 75)

print(f"Interface checks: {passed}/{total}")

print(f"Backend interface verified: {overall_passed}")

print(f"Report saved: {report_path}")

assert overall_passed, (
    "Backend interface verification failed."
)

print("\nOVERALL STATUS: BACKEND_INTERFACE_VERIFIED")
