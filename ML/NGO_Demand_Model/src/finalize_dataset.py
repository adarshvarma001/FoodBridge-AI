import json
import logging
import sys

from datetime import datetime, timezone

import numpy as np
import pandas as pd

from src.config import (
    REPORTS_DIR,
    GENERATED_DEMAND_PATH,
    MODEL_READY_DATASET_PATH,
    SIMULATION_PROFILE_PATH,
    HOLIDAY_CALENDAR_PATH,
    GENERATION_REPORT_PATH,
    FINAL_HISTORY_REPORT_PATH,
    FINAL_SPLIT_REPORT_PATH,
    FINAL_LEAKAGE_REPORT_PATH,
    FINAL_STATISTICAL_REPORT_PATH,
    FINAL_BASELINE_EVALUATION_REPORT_PATH,
    FINAL_BASELINE_METRICS_PATH,
    FINAL_STATISTICAL_FIGURES_DIR,
    FINAL_BASELINE_FIGURES_DIR,
    FINAL_READINESS_REPORT_PATH,
    FINAL_READINESS_CHECKS_PATH,
    FINAL_DATASET_CARD_PATH,
    FINAL_READINESS_STATUS,
    EXPECTED_FINAL_HISTORICAL_SHAPE,
    EXPECTED_FINAL_MODEL_READY_SHAPE,
    EXPECTED_FINAL_PROFILE_SHAPE,
    EXPECTED_FINAL_CALENDAR_SHAPE,
    EXPECTED_SPLIT_RECORDS,
    EXPECTED_BASELINE_COUNT,
    EXPECTED_STATISTICAL_FIGURES,
    EXPECTED_BASELINE_FIGURES,
    TARGET_MAE_IMPROVEMENT,
    MODEL_NAME,
    MODEL_VERSION,
    MODEL_FEATURES,
    MODEL_CATEGORICAL_FEATURES,
    MODEL_NUMERICAL_FEATURES,
    FINAL_FEATURE_ROLES,
    TARGET_COLUMN,
    FORECAST_PROTOCOL,
    FORECAST_CUTOFF,
    FORECAST_HORIZON_DAYS,
    BENEFICIARY_FEATURE_ASSUMPTION,
    SPLIT_DATE_RANGES,
    GENERATION_RANDOM_STATE,
    INVENTORY_RANDOM_STATE,
    PROCUREMENT_PROBABILITY_RANGE,
    PROCUREMENT_QUANTITY_RATIO_RANGE
)

from src.generate_dataset import calculate_sha256
from src.validate_relationships import create_result


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S"
)

logger = logging.getLogger(__name__)


# ==========================================
# LOAD VALIDATION REPORTS
# ==========================================

def load_report(path):

    if not path.exists():
        raise FileNotFoundError(path)

    with open(path, "r", encoding="utf-8") as file:
        return json.load(file)


def load_reports():

    report_paths = {
        "generation": GENERATION_REPORT_PATH,

        "inventory": (
            REPORTS_DIR
            / "inventory_comparison_report.json"
        ),

        "history": FINAL_HISTORY_REPORT_PATH,

        "splits": FINAL_SPLIT_REPORT_PATH,

        "leakage": FINAL_LEAKAGE_REPORT_PATH,

        "statistics": FINAL_STATISTICAL_REPORT_PATH,

        "baselines": FINAL_BASELINE_EVALUATION_REPORT_PATH
    }

    reports = {}

    for name, path in report_paths.items():

        reports[name] = load_report(path)

        logger.info(
            "Report loaded: %s",
            name
        )

    return reports


# ==========================================
# VALIDATION HELPER
# ==========================================

def add_check(
    results,
    name,
    checked,
    errors,
    description
):

    results.append(
        create_result(
            name,
            checked,
            errors,
            description
        )
    )


# ==========================================
# VALIDATE PREREQUISITE REPORTS
# ==========================================

def validate_reports(reports, results):

    expected_statuses = {
        "generation": "PASSED",
        "inventory": "PASSED",
        "history": "PASSED",
        "splits": "PASSED",
        "leakage": "PASSED",
        "statistics": "COMPLETED",
        "baselines": "COMPLETED"
    }

    for name, expected in expected_statuses.items():

        actual = reports[name].get(
            "overall_status"
        )

        add_check(
            results,
            f"Prerequisite report: {name}",
            1,
            int(actual != expected),
            f"Expected {expected}; found {actual}."
        )


# ==========================================
# VALIDATE DATASET FILES
# ==========================================

def validate_dataset_files(results):

    specifications = {
        "historical": (
            GENERATED_DEMAND_PATH,
            EXPECTED_FINAL_HISTORICAL_SHAPE
        ),

        "model_ready": (
            MODEL_READY_DATASET_PATH,
            EXPECTED_FINAL_MODEL_READY_SHAPE
        ),

        "simulation_profiles": (
            SIMULATION_PROFILE_PATH,
            EXPECTED_FINAL_PROFILE_SHAPE
        ),

        "holiday_calendar": (
            HOLIDAY_CALENDAR_PATH,
            EXPECTED_FINAL_CALENDAR_SHAPE
        )
    }

    metadata = {}

    for name, (path, expected_shape) in (
        specifications.items()
    ):

        if not path.exists():
            raise FileNotFoundError(path)

        df = pd.read_csv(path)

        add_check(
            results,
            f"Dataset shape: {name}",
            len(df),
            int(df.shape != expected_shape),
            "Dataset dimensions must match specification."
        )

        metadata[name] = {
            "filename": path.name,
            "rows": int(df.shape[0]),
            "columns": int(df.shape[1]),
            "size_bytes": path.stat().st_size,
            "sha256": calculate_sha256(path)
        }

        logger.info(
            "%s verified: %s",
            name,
            df.shape
        )

    return metadata


# ==========================================
# VALIDATE CHECKSUM CONTINUITY
# ==========================================

def validate_checksums(
    reports,
    metadata,
    results
):

    for report_name in [
        "splits",
        "leakage",
        "baselines"
    ]:

        source_hashes = reports[
            report_name
        ]["source_checksums"]

        for dataset_name in [
            "historical",
            "model_ready"
        ]:

            current_hash = metadata[
                dataset_name
            ]["sha256"]

            previous_hash = source_hashes[
                dataset_name
            ]

            add_check(
                results,
                f"{report_name}: {dataset_name} checksum",
                1,
                int(current_hash != previous_hash),
                "Dataset must remain unchanged."
            )

    statistical_hash = reports[
        "statistics"
    ]["source_sha256"]

    add_check(
        results,
        "Statistical analysis checksum",
        1,
        int(
            statistical_hash
            != metadata["model_ready"]["sha256"]
        ),
        "Dataset must match statistical analysis."
    )

    generated_files = reports[
        "generation"
    ]["output_files"]

    for name in [
        "historical",
        "model_ready",
        "simulation_profiles"
    ]:

        filename = metadata[name]["filename"]

        recorded_hash = generated_files[
            filename
        ]["sha256"]

        add_check(
            results,
            f"Generation checksum: {name}",
            1,
            int(
                recorded_hash
                != metadata[name]["sha256"]
            ),
            "Generated artifact must remain unchanged."
        )

    calendar_hash = reports[
        "generation"
    ]["source_checksums"]["holiday_calendar"]

    add_check(
        results,
        "Holiday calendar checksum",
        1,
        int(
            calendar_hash
            != metadata["holiday_calendar"]["sha256"]
        ),
        "Calendar must match generation source."
    )


# ==========================================
# VALIDATE MODEL CONFIGURATION
# ==========================================

def validate_model_configuration(results):

    add_check(
        results,
        "Model feature count",
        len(MODEL_FEATURES),
        abs(len(MODEL_FEATURES) - 12),
        "Exactly twelve model features."
    )

    add_check(
        results,
        "Unique model features",
        len(MODEL_FEATURES),
        len(MODEL_FEATURES)
        - len(set(MODEL_FEATURES)),
        "Feature names must be unique."
    )

    add_check(
        results,
        "Target exclusion",
        len(MODEL_FEATURES),
        int(TARGET_COLUMN in MODEL_FEATURES),
        "Target cannot enter model inputs."
    )

    add_check(
        results,
        "Categorical feature count",
        len(MODEL_CATEGORICAL_FEATURES),
        abs(len(MODEL_CATEGORICAL_FEATURES) - 3),
        "Three categorical features required."
    )

    add_check(
        results,
        "Numerical feature count",
        len(MODEL_NUMERICAL_FEATURES),
        abs(len(MODEL_NUMERICAL_FEATURES) - 9),
        "Nine numerical features required."
    )

    role_features = {
        feature
        for feature, role in FINAL_FEATURE_ROLES.items()
        if role == "MODEL_FEATURE"
    }

    add_check(
        results,
        "Feature role consistency",
        len(MODEL_FEATURES),
        len(
            role_features.symmetric_difference(
                MODEL_FEATURES
            )
        ),
        "Feature roles must match model inputs."
    )

    add_check(
        results,
        "Chronological split record total",
        sum(EXPECTED_SPLIT_RECORDS.values()),
        abs(
            sum(EXPECTED_SPLIT_RECORDS.values())
            - EXPECTED_FINAL_MODEL_READY_SHAPE[0]
        ),
        "Split counts must match model-ready dataset."
    )

    add_check(
        results,
        "Forecast horizon",
        1,
        int(FORECAST_HORIZON_DAYS != 1),
        "Forecast horizon must be one day."
    )


# ==========================================
# VALIDATE STATISTICAL ANALYSIS
# ==========================================

def validate_statistics(reports, results):

    statistics = reports["statistics"]

    add_check(
        results,
        "Test statistics not calculated",
        1,
        int(
            statistics[
                "test_statistics_calculated"
            ] is not False
        ),
        "Final test set must remain reserved."
    )

    add_check(
        results,
        "Outlier preservation",
        1,
        int(
            statistics["outliers_removed"]
            is not False
        ),
        "Valid outliers must remain in the dataset."
    )

    add_check(
        results,
        "Statistical analysis scope",
        2,
        len(
            set(statistics["analysis_scope"])
            .symmetric_difference(
                {"train", "validation"}
            )
        ),
        "Only train and validation may be analyzed."
    )

    figure_count = len(
        list(
            FINAL_STATISTICAL_FIGURES_DIR.glob(
                "*.png"
            )
        )
    )

    add_check(
        results,
        "Statistical figure count",
        figure_count,
        abs(
            figure_count
            - EXPECTED_STATISTICAL_FIGURES
        ),
        "All statistical figures must exist."
    )


# ==========================================
# VALIDATE BASELINE BENCHMARK
# ==========================================

def validate_baselines(reports, results):

    baseline = reports["baselines"]

    metrics = pd.read_csv(
        FINAL_BASELINE_METRICS_PATH
    )

    add_check(
        results,
        "Baseline model count",
        len(metrics),
        abs(
            len(metrics)
            - EXPECTED_BASELINE_COUNT
        ),
        "All six baseline methods must be evaluated."
    )

    add_check(
        results,
        "Baseline evaluation split",
        1,
        int(
            baseline["evaluation_split"]
            != "validation"
        ),
        "Baselines must use validation data."
    )

    add_check(
        results,
        "Baseline validation records",
        baseline["validation_records"],
        abs(
            baseline["validation_records"]
            - EXPECTED_SPLIT_RECORDS["validation"]
        ),
        "Validation record count must match."
    )

    add_check(
        results,
        "Test baseline metrics not calculated",
        1,
        int(
            baseline["test_metrics_calculated"]
            is not False
        ),
        "Test set must remain reserved."
    )

    add_check(
        results,
        "ML training not started",
        1,
        int(
            baseline["ml_model_trained"]
            is not False
        ),
        "ML training begins in the next stage."
    )

    best = metrics.sort_values(
        ["mae", "rmse"]
    ).iloc[0]

    add_check(
        results,
        "Best baseline identity",
        1,
        int(
            best["baseline"]
            != baseline["best_baseline"]
        ),
        "Baseline ranking must be consistent."
    )

    add_check(
        results,
        "Benchmark MAE consistency",
        1,
        int(
            not np.isclose(
                best["mae"],
                baseline["benchmark_mae"]
            )
        ),
        "Reported benchmark must match metrics."
    )

    add_check(
        results,
        "Benchmark metric validity",
        1,
        int(
            not np.isfinite(
                baseline["benchmark_mae"]
            )
            or baseline["benchmark_mae"] <= 0
        ),
        "Benchmark MAE must be positive and finite."
    )

    figure_count = len(
        list(
            FINAL_BASELINE_FIGURES_DIR.glob(
                "*.png"
            )
        )
    )

    add_check(
        results,
        "Baseline figure count",
        figure_count,
        abs(
            figure_count
            - EXPECTED_BASELINE_FIGURES
        ),
        "All baseline figures must exist."
    )

    return {
        "best_baseline": baseline["best_baseline"],
        "mae": baseline["benchmark_mae"],
        "rmse": baseline["benchmark_rmse"],
        "r2": baseline["benchmark_r2"],
        "wape": baseline["benchmark_wape"],
        "bias": baseline["benchmark_bias"],
        "target_improvement_percentage": (
            TARGET_MAE_IMPROVEMENT * 100
        ),
        "experimental_target_mae": (
            baseline["benchmark_mae"]
            * (1 - TARGET_MAE_IMPROVEMENT)
        )
    }


# ==========================================
# BUILD FINAL READINESS REPORT
# ==========================================

def build_report(
    reports,
    metadata,
    benchmark,
    results
):

    passed = sum(
        check["status"] == "PASSED"
        for check in results
    )

    failed = len(results) - passed

    return {
        "project": "FoodBridge AI",

        "module": MODEL_NAME,

        "model_version": MODEL_VERSION,

        "generated_at": datetime.now(
            timezone.utc
        ).isoformat(),

        "dataset_type": "SYNTHETIC",

        "problem_type": "REGRESSION",

        "overall_status": (
            FINAL_READINESS_STATUS
            if failed == 0
            else "FAILED"
        ),

        "total_checks": len(results),

        "passed_checks": passed,

        "failed_checks": failed,

        "dataset_files": metadata,

        "dataset_summary": {
            "historical_records": 328800,
            "model_ready_records": 319800,
            "warmup_records": 9000,
            "unique_ngos": 300,
            "unique_cities": 20,
            "model_features": len(MODEL_FEATURES)
        },

        "forecast_configuration": {
            "protocol": FORECAST_PROTOCOL,
            "cutoff": FORECAST_CUTOFF,
            "horizon_days": FORECAST_HORIZON_DAYS
        },

        "feature_configuration": {
            "model_features": MODEL_FEATURES,
            "categorical_features":
                MODEL_CATEGORICAL_FEATURES,
            "numerical_features":
                MODEL_NUMERICAL_FEATURES,
            "feature_roles": FINAL_FEATURE_ROLES,
            "target": TARGET_COLUMN
        },

        "chronological_splits": {
            name: {
                **SPLIT_DATE_RANGES[name],
                "records": count
            }
            for name, count in
            EXPECTED_SPLIT_RECORDS.items()
        },

        "generation_provenance": {
            "generation_random_state":
                GENERATION_RANDOM_STATE,
            "inventory_random_state":
                INVENTORY_RANDOM_STATE,
            "procurement_probability_range":
                PROCUREMENT_PROBABILITY_RANGE,
            "procurement_quantity_ratio_range":
                PROCUREMENT_QUANTITY_RATIO_RANGE
        },

        "validation_summary": {
            name: {
                "status": report.get(
                    "overall_status"
                ),
                "total_checks": report.get(
                    "total_checks"
                ),
                "passed_checks": report.get(
                    "passed_checks"
                ),
                "failed_checks": report.get(
                    "failed_checks"
                )
            }
            for name, report in reports.items()
        },

        "distribution_drift": reports[
            "statistics"
        ]["drift_summary"],

        "baseline_benchmark": benchmark,

        "known_limitations": [
            "All NGO and demand records are synthetic.",

            BENEFICIARY_FEATURE_ASSUMPTION,

            "Historical demand must be available "
            "before each forecast.",

            "High month drift reflects different "
            "calendar coverage.",

            "The model is not yet validated on "
            "real-world NGO data.",

            "Inventory values represent simulated "
            "opening-day stock snapshots.",

            "Demand forecasting and food allocation "
            "must remain separate."
        ],

        "test_metrics_calculated": False,

        "ml_model_trained": False,

        "production_ready": False,

        "checks": results
    }


# ==========================================
# GENERATE DATASET CARD
# ==========================================

def create_dataset_card(report):

    benchmark = report["baseline_benchmark"]

    feature_rows = "\n".join(
        f"| `{feature}` | {role} |"
        for feature, role
        in FINAL_FEATURE_ROLES.items()
    )

    split_rows = "\n".join(
        f"| {name} | {details['start']} | "
        f"{details['end']} | "
        f"{details['records']:,} |"
        for name, details
        in report["chronological_splits"].items()
    )

    limitations = "\n".join(
        f"- {item}"
        for item in report["known_limitations"]
    )

    content = f"""# FoodBridge AI - NGO Demand Dataset Card

## Dataset Overview

- Dataset type: Synthetic
- Model version: {MODEL_VERSION}
- Problem type: Regression
- Forecast horizon: One day ahead
- Historical records: 328,800
- Model-ready records: 319,800
- NGOs: 300
- Cities: 20
- Model features: 12
- Target: `{TARGET_COLUMN}`

## Intended Use

Forecast gross daily meal demand for individual NGOs.
The predictions support downstream food redistribution
and allocation decisions.

## Chronological Data Splits

| Split | Start date | End date | Records |
|---|---|---|---:|
{split_rows}

## Feature Definitions

| Feature | Role |
|---|---|
{feature_rows}

## Forecast Protocol

Rolling one-day-ahead forecasting.

Historical demand must be observed before the forecast.
Planned beneficiary counts must be available at the cutoff.

## Baseline Benchmark

| Metric | Value |
|---|---:|
| Best baseline | {benchmark['best_baseline']} |
| MAE | {benchmark['mae']:.6f} |
| RMSE | {benchmark['rmse']:.6f} |
| R2 | {benchmark['r2']:.6f} |
| WAPE | {benchmark['wape']:.6f}% |
| Bias | {benchmark['bias']:.6f} |
| Experimental target MAE | {benchmark['experimental_target_mae']:.6f} |

## Validation Status

- Overall status: {report['overall_status']}
- Readiness checks: {report['total_checks']}
- Passed: {report['passed_checks']}
- Failed: {report['failed_checks']}
- Test metrics calculated: False
- ML model trained: False

## Known Limitations

{limitations}

## Production Readiness

This dataset is intended for academic MVP development.
Real-world validation is required before operational use.
"""

    FINAL_DATASET_CARD_PATH.write_text(
        content,
        encoding="utf-8"
    )

    logger.info(
        "Dataset card saved: %s",
        FINAL_DATASET_CARD_PATH
    )


# ==========================================
# SAVE FINAL REPORTS
# ==========================================

def save_reports(report, results):

    REPORTS_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    with open(
        FINAL_READINESS_REPORT_PATH,
        "w",
        encoding="utf-8"
    ) as file:

        json.dump(
            report,
            file,
            indent=4,
            allow_nan=False
        )

    pd.DataFrame(results).to_csv(
        FINAL_READINESS_CHECKS_PATH,
        index=False
    )

    logger.info(
        "Readiness report saved: %s",
        FINAL_READINESS_REPORT_PATH
    )

    logger.info(
        "Readiness checks saved: %s",
        FINAL_READINESS_CHECKS_PATH
    )

    if report["failed_checks"] == 0:

        create_dataset_card(report)


# ==========================================
# MAIN EXECUTION
# ==========================================

def main():

    try:

        logger.info(
            "Starting final dataset readiness validation"
        )

        results = []

        reports = load_reports()

        validate_reports(
            reports,
            results
        )

        metadata = validate_dataset_files(
            results
        )

        validate_checksums(
            reports,
            metadata,
            results
        )

        validate_model_configuration(
            results
        )

        validate_statistics(
            reports,
            results
        )

        benchmark = validate_baselines(
            reports,
            results
        )

        report = build_report(
            reports,
            metadata,
            benchmark,
            results
        )

        save_reports(
            report,
            results
        )

        print("\n" + "=" * 100)

        print(
            "FOODBRIDGE AI - FINAL DATASET READINESS"
        )

        print("=" * 100)

        print(
            pd.DataFrame(results)[
                [
                    "check_name",
                    "records_checked",
                    "error_count",
                    "status"
                ]
            ].to_string(index=False)
        )

        print("\nDATASET SUMMARY")

        print(
            json.dumps(
                report["dataset_summary"],
                indent=4
            )
        )

        print("\nBASELINE BENCHMARK")

        print(
            json.dumps(
                benchmark,
                indent=4
            )
        )

        print("\n" + "=" * 100)

        print(
            "Total checks:",
            report["total_checks"]
        )

        print(
            "Passed:",
            report["passed_checks"]
        )

        print(
            "Failed:",
            report["failed_checks"]
        )

        print("Test metrics calculated: False")

        print("ML model trained: False")

        print("Production ready: False")

        print(
            "Overall status:",
            report["overall_status"]
        )

        print("=" * 100)

        return (
            0
            if report["failed_checks"] == 0
            else 1
        )

    except Exception:

        logger.exception(
            "Final dataset readiness validation failed."
        )

        return 1


if __name__ == "__main__":

    sys.exit(main())