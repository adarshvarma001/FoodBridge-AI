
import sys
import json
import hashlib
import platform
import subprocess

from pathlib import Path
from datetime import datetime, timezone
from importlib.metadata import version


# ============================================================
# PROJECT CONFIGURATION
# ============================================================

VERIFICATION_DIR = Path(__file__).resolve().parent

DEPLOYMENT_DIR = VERIFICATION_DIR.parent

PROJECT_ROOT = DEPLOYMENT_DIR.parent

PACKAGE_DIR = (
    DEPLOYMENT_DIR / "foodbridge_ngo_demand_v1"
)

MODEL_PATH = (
    PACKAGE_DIR
    / "models"
    / "foodbridge_ngo_demand_model_v1.joblib"
)

ZIP_PATH = (
    DEPLOYMENT_DIR
    / "foodbridge_ngo_demand_v1_deployment.zip"
)

EXPECTED_MODEL_SHA256 = (
    "161f520b045b05a64fdd4a34f2b78b51a"
    "72d36de7e333417be60602d823e4ceb"
)

EXPECTED_ZIP_SHA256 = (
    "57f814e6acf2e2da1a11da49f30852afb"
    "8e3f9e16cbf2bf11c21cd9a9e617b47"
)

print("=" * 80)
print("FOODBRIDGE AI - FINAL LOCAL DEPLOYMENT")
print("=" * 80)


# ============================================================
# UTILITY FUNCTIONS
# ============================================================

def load_json(path):

    with open(path, encoding="utf-8") as file:
        return json.load(file)


def save_json(path, data):

    with open(path, "w", encoding="utf-8") as file:

        json.dump(
            data,
            file,
            indent=4,
            allow_nan=False
        )


def calculate_sha256(path):

    sha256 = hashlib.sha256()

    with open(path, "rb") as file:

        for chunk in iter(
            lambda: file.read(1024 * 1024),
            b""
        ):
            sha256.update(chunk)

    return sha256.hexdigest()


# ============================================================
# LOAD PREVIOUS VERIFICATION REPORTS
# ============================================================

stage_seven = load_json(
    PACKAGE_DIR
    / "reports"
    / "deployment_readiness_report.json"
)

evaluation = load_json(
    PACKAGE_DIR
    / "reports"
    / "final_model_evaluation_report.json"
)

equivalence = load_json(
    VERIFICATION_DIR
    / "local_prediction_equivalence_report.json"
)

backend = load_json(
    VERIFICATION_DIR
    / "backend_interface_verification_report.json"
)

metadata = load_json(
    PACKAGE_DIR
    / "models"
    / "model_metadata.json"
)

manifest = load_json(
    PACKAGE_DIR / "deployment_manifest.json"
)


# ============================================================
# VERIFY ORIGINAL DEPLOYMENT ARTIFACTS
# ============================================================

model_hash = calculate_sha256(MODEL_PATH)

zip_hash = calculate_sha256(ZIP_PATH)

model_integrity = (
    model_hash == EXPECTED_MODEL_SHA256
)

zip_integrity = (
    zip_hash == EXPECTED_ZIP_SHA256
)

manifest_results = []

for item in manifest["files"]:

    path = PACKAGE_DIR / item["relative_path"]

    passed = (
        path.is_file()
        and path.stat().st_size == item["size_bytes"]
        and calculate_sha256(path) == item["sha256"]
    )

    manifest_results.append(passed)

manifest_integrity = (
    len(manifest_results) == 17
    and all(manifest_results)
)

print("\nARTIFACT INTEGRITY")

print(f"Model integrity: {model_integrity}")

print(f"ZIP integrity: {zip_integrity}")

print(
    f"Manifest files verified: "
    f"{sum(manifest_results)}/17"
)

assert model_integrity
assert zip_integrity
assert manifest_integrity


# ============================================================
# VERIFY LOCAL DEPENDENCIES
# ============================================================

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

pip_check = subprocess.run(
    [sys.executable, "-m", "pip", "check"],
    capture_output=True,
    text=True,
    timeout=120
)

dependencies_verified = (
    pip_check.returncode == 0
)

print("\nLOCAL ENVIRONMENT")

print(f"Python: {platform.python_version()}")

print(f"Operating system: {platform.platform()}")

for package, installed_version in dependencies.items():

    print(f"{package}: {installed_version}")

print(
    f"Dependency integrity: "
    f"{dependencies_verified}"
)

assert dependencies_verified


# ============================================================
# REEXECUTE LOCAL AUTOMATED TESTS
# ============================================================

test_result = subprocess.run(
    [
        sys.executable,
        "-m",
        "unittest",
        "discover",
        "-s",
        "tests",
        "-v"
    ],
    cwd=PACKAGE_DIR,
    capture_output=True,
    text=True,
    timeout=300
)

test_output = (
    test_result.stdout
    + "\n"
    + test_result.stderr
)

test_report_path = (
    VERIFICATION_DIR
    / "local_automated_test_results.txt"
)

test_report_path.write_text(
    test_output,
    encoding="utf-8"
)

tests_passed = (
    test_result.returncode == 0
    and "Ran 22 tests" in test_output
)

print("\nAUTOMATED TEST VERIFICATION")

print(test_output)

assert tests_passed


# ============================================================
# GENERATE WINDOWS REQUIREMENTS
# ============================================================

requirements_path = (
    VERIFICATION_DIR
    / "requirements-windows.txt"
)

requirements_content = (
    "# FoodBridge AI - NGO Demand Model\n"
    "# Verified Windows deployment environment\n"
    f"# Python {platform.python_version()}\n\n"
)

requirements_content += "\n".join(
    f"{package}=={installed_version}"
    for package, installed_version
    in dependencies.items()
)

requirements_path.write_text(
    requirements_content + "\n",
    encoding="utf-8"
)

# Save complete environment snapshot.

freeze_result = subprocess.run(
    [sys.executable, "-m", "pip", "freeze"],
    capture_output=True,
    text=True,
    timeout=120,
    check=True
)

(
    VERIFICATION_DIR
    / "requirements-windows-lock.txt"
).write_text(
    freeze_result.stdout,
    encoding="utf-8"
)

print("\nWINDOWS REQUIREMENTS GENERATED")


# ============================================================
# FINAL COMPLETION CHECKS
# ============================================================

checks = {
    "deployment_zip_integrity": zip_integrity,

    "final_model_integrity": model_integrity,

    "deployment_manifest_integrity": manifest_integrity,

    "local_dependency_integrity": dependencies_verified,

    "colab_deployment_readiness": (
        stage_seven["overall_status"]
        == "READY_FOR_LOCAL_INTEGRATION"
    ),

    "independent_model_evaluation": (
        evaluation["evaluation_passed"] is True
    ),

    "local_automated_tests": tests_passed,

    "cross_platform_prediction_equivalence": (
        equivalence["prediction_equivalence_verified"]
        is True
    ),

    "local_batch_consistency": (
        equivalence["batch_records_verified"]
        == equivalence["batch_records_total"]
        == 10
    ),

    "backend_interface_verification": (
        backend["backend_interface_verified"]
        is True
        and backend["checks_passed"]
        == backend["checks_total"]
        == 10
    ),

    "windows_requirements_generated": (
        requirements_path.is_file()
    ),

    "original_model_preserved": (
        model_hash == EXPECTED_MODEL_SHA256
    )
}

passed = sum(checks.values())

total = len(checks)

overall_passed = all(checks.values())

print("\nFINAL COMPLETION CHECKS")

for name, result in checks.items():

    status = "PASSED" if result else "FAILED"

    print(f"{name}: {status}")

assert overall_passed, (
    "Final deployment verification failed."
)


# ============================================================
# GENERATE FINAL COMPLETION REPORT
# ============================================================

report = {
    "project": "FoodBridge AI",

    "model_name": "NGO Demand Prediction Model",

    "model_version": metadata["model_version"],

    "algorithm": "LightGBM",

    "stage": 8,

    "stage_name": "Local Integration and Backend Readiness",

    "created_at": datetime.now(timezone.utc).isoformat(),

    "training_environment": {
        "platform": "Google Colab",
        "python_version": metadata["training_python_version"],
        "dependencies": metadata["dependencies"]
    },

    "deployment_environment": {
        "platform": platform.platform(),
        "python_version": platform.python_version(),
        "dependencies": dependencies
    },

    "training_records": metadata["training_records"],

    "test_records": metadata["test_records"],

    "input_features": metadata["input_features"],

    "test_metrics": metadata["test_metrics"],

    "baseline_comparison": metadata["baseline_comparison"],

    "model_sha256": model_hash,

    "deployment_zip_sha256": zip_hash,

    "manifest_files_verified": sum(manifest_results),

    "colab_automated_tests_passed": 22,

    "local_automated_tests_passed": 22,

    "prediction_fields_verified": (
        equivalence["field_checks_passed"]
    ),

    "local_batch_records_verified": (
        equivalence["batch_records_verified"]
    ),

    "backend_interface_checks_passed": (
        backend["checks_passed"]
    ),

    "completion_checks": checks,

    "completion_checks_passed": passed,

    "completion_checks_total": total,

    "completed_stages": list(range(1, 9)),

    "total_stages": 8,

    "development_completion_percentage": 100,

    "model_retrained_during_deployment": False,

    "model_configuration_changed": False,

    "local_integration_completed": True,

    "python_interface_ready": True,

    "academic_mvp_ready": True,

    "synthetic_dataset": True,

    "actual_backend_implemented": False,

    "combined_model_integration_verified": False,

    "production_ready": False,

    "known_limitations": [
        "Model trained and evaluated on synthetic data.",
        "Cross-platform equivalence verified on one saved reference input.",
        "Local batch consistency verified on ten sample records.",
        "Full independent test dataset equivalence not verified on Windows.",
        "No real-world NGO demand validation performed.",
        "Allocation output is advisory.",
        "Actual backend API integration remains pending.",
        "Combined urgency and demand model integration remains pending."
    ],

    "overall_status": "MODEL_DEVELOPMENT_COMPLETED"
}

report_path = (
    VERIFICATION_DIR
    / "final_model_completion_report.json"
)

save_json(report_path, report)


# ============================================================
# GENERATE HUMAN-READABLE DOCUMENTATION
# ============================================================

documentation = f"""# FoodBridge AI

## NGO Demand Prediction Model - Final Completion

### Model Information

- Model version: {metadata["model_version"]}
- Algorithm: LightGBM
- Forecast horizon: 1 day
- Input features: {len(metadata["input_features"])}
- Training records: {metadata["training_records"]:,}
- Independent test records: {metadata["test_records"]:,}

### Independent Test Performance

- MAE: 42.651797 meals
- RMSE: 63.767093 meals
- R2: 0.975455
- WAPE: 5.684332%
- Improvement over weekly baseline: 14.159153%

### Deployment Environment

- Operating system: {platform.system()}
- Python: {platform.python_version()}
- Environment: .venv-deployment

### Verification Results

| Verification | Result |
|---|---|
| Deployment ZIP integrity | Passed |
| Model integrity | Passed |
| Manifest files | 17/17 |
| Colab automated tests | 22/22 |
| Windows automated tests | 22/22 |
| Reference prediction fields | {equivalence["field_checks_passed"]}/{equivalence["field_checks_total"]} |
| Local batch consistency | 10/10 |
| Backend interface checks | 10/10 |
| Final completion checks | {passed}/{total} |

### Development Status

- All eight development stages completed.
- Model training completed.
- Independent evaluation completed.
- Serialization completed.
- Windows deployment completed.
- Python prediction interface verified.
- Academic MVP ready.
- Production readiness not established.

### Model Integrity

SHA256:

{model_hash}

### Limitations

The model uses synthetic data and requires real-world
validation before production deployment.

Cross-platform prediction equivalence was verified
for one saved reference input.

The actual backend APIs and combined integration
with the Donation Urgency Model remain pending.

### Final Status

MODEL_DEVELOPMENT_COMPLETED
"""

documentation_path = (
    VERIFICATION_DIR
    / "FINAL_MODEL_COMPLETION.md"
)

documentation_path.write_text(
    documentation,
    encoding="utf-8"
)


# ============================================================
# FINAL SUMMARY
# ============================================================

print("\n" + "=" * 80)
print("FOODBRIDGE AI - FINAL MODEL COMPLETION SUMMARY")
print("=" * 80)

print(f"Final completion checks: {passed}/{total}")

print("Local automated tests: 22/22")

print("Backend interface checks: 10/10")

print("Model integrity: VERIFIED")

print("Windows dependency configuration: SAVED")

print("\nDEVELOPMENT STAGES")

for stage in range(1, 9):

    print(f"STAGE {stage}: COMPLETED")

print("\nModel retrained: False")

print("Model configuration changed: False")

print("Local integration completed: True")

print("Academic MVP ready: True")

print("Production ready: False")

print("\nFINAL GENERATED FILES")

for path in [
    requirements_path,
    VERIFICATION_DIR / "requirements-windows-lock.txt",
    test_report_path,
    report_path,
    documentation_path
]:

    print(path.name)

print("\nMODEL DEVELOPMENT COMPLETION: 100%")

print("\nOVERALL STATUS: MODEL_DEVELOPMENT_COMPLETED")
