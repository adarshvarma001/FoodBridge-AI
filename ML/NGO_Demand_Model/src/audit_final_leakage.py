import json
import logging
import sys

from datetime import datetime, timezone

import numpy as np
import pandas as pd

from src.config import (
    GENERATED_DEMAND_PATH,
    MODEL_READY_DATASET_PATH,
    FINAL_HISTORY_REPORT_PATH,
    FINAL_SPLIT_REPORT_PATH,
    FINAL_LEAKAGE_REPORT_PATH,
    FINAL_LEAKAGE_CHECKS_PATH,
    FINAL_FEATURE_AUDIT_PATH,
    FINAL_CORRELATION_REPORT_PATH,
    FINAL_FEATURE_ROLES,
    MODEL_FEATURES,
    MODEL_CATEGORICAL_FEATURES,
    MODEL_NUMERICAL_FEATURES,
    EXCLUDED_MODEL_COLUMNS,
    CONDITIONAL_MODEL_FEATURES,
    FINAL_HISTORICAL_WINDOWS,
    FINAL_HIGH_CORRELATION_THRESHOLD,
    BENEFICIARY_FEATURE_ASSUMPTION,
    FORECAST_PROTOCOL,
    FORECAST_CUTOFF,
    FORECAST_HORIZON_DAYS,
    SPLIT_DATE_RANGES,
    EXPECTED_SPLIT_RECORDS,
    REPORTS_DIR,
    TARGET_COLUMN
)

from src.validate_relationships import create_result
from src.generate_dataset import calculate_sha256


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S"
)

logger = logging.getLogger(__name__)


# ==========================================
# LOAD PREREQUISITE REPORTS
# ==========================================

def load_report(path):

    with open(path, "r", encoding="utf-8") as file:

        return json.load(file)


def load_datasets():

    history_report = load_report(
        FINAL_HISTORY_REPORT_PATH
    )

    split_report = load_report(
        FINAL_SPLIT_REPORT_PATH
    )

    for name, report in [
        ("Historical reconstruction", history_report),
        ("Chronological validation", split_report)
    ]:

        if report["overall_status"] != "PASSED":

            raise ValueError(
                f"{name} must pass before leakage audit."
            )

    source_paths = {
        "historical": GENERATED_DEMAND_PATH,
        "model_ready": MODEL_READY_DATASET_PATH
    }

    source_hashes = {
        name: calculate_sha256(path)
        for name, path in source_paths.items()
    }

    if source_hashes != split_report["source_checksums"]:

        raise ValueError(
            "Dataset checksums changed after split validation."
        )

    df = pd.read_csv(
        MODEL_READY_DATASET_PATH
    )

    df["date"] = pd.to_datetime(
        df["date"],
        format="%Y-%m-%d",
        errors="raise"
    )

    df = df.sort_values(
        ["ngo_id", "date"]
    ).reset_index(drop=True)

    logger.info(
        "Model-ready dataset loaded: %s",
        df.shape
    )

    return (
        df,
        history_report,
        split_report,
        source_hashes
    )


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
# FEATURE AVAILABILITY AUDIT
# ==========================================

def create_feature_audit():

    availability = {

        "city": (
            "KNOWN",
            "NGO master data"
        ),

        "ngo_type": (
            "KNOWN",
            "NGO master data"
        ),

        "beneficiary_group": (
            "KNOWN",
            "NGO master data"
        ),

        "daily_capacity_meals": (
            "KNOWN",
            "Configured NGO capacity"
        ),

        "current_beneficiaries": (
            "CONDITIONAL",
            BENEFICIARY_FEATURE_ASSUMPTION
        ),

        "previous_day_demand": (
            "HISTORICAL",
            "Observed demand before forecast date"
        ),

        "previous_week_avg_demand": (
            "HISTORICAL",
            "Mean demand from preceding seven days"
        ),

        "previous_month_avg_demand": (
            "HISTORICAL",
            "Mean demand from preceding thirty days"
        ),

        "day_of_week": (
            "KNOWN_IN_ADVANCE",
            "Derived from forecast date"
        ),

        "month": (
            "KNOWN_IN_ADVANCE",
            "Derived from forecast date"
        ),

        "is_weekend": (
            "KNOWN_IN_ADVANCE",
            "Derived from forecast date"
        ),

        "is_holiday": (
            "KNOWN_IN_ADVANCE",
            "Regional holiday calendar"
        ),

        "ngo_id": (
            "IDENTIFIER",
            "Used for grouping and lookup"
        ),

        "date": (
            "IDENTIFIER",
            "Used for chronological splitting"
        ),

        "available_food_stock": (
            "OPERATIONAL",
            "Used by allocation module"
        ),

        "days_since_last_donation": (
            "OPERATIONAL",
            "Used by operational module"
        ),

        TARGET_COLUMN: (
            "FUTURE_TARGET",
            "Unavailable at forecast time"
        )
    }

    records = []

    for feature, role in FINAL_FEATURE_ROLES.items():

        status, source = availability[feature]

        records.append({
            "feature": feature,
            "role": role,
            "availability": status,
            "included_in_model": (
                feature in MODEL_FEATURES
            ),
            "source_or_assumption": source
        })

    return pd.DataFrame(records)


# ==========================================
# VALIDATE FEATURE CONFIGURATION
# ==========================================

def validate_feature_configuration(
    df,
    feature_audit,
    results
):

    add_check(
        results,
        "Unique model features",
        len(MODEL_FEATURES),
        len(MODEL_FEATURES)
        - len(set(MODEL_FEATURES)),
        "Model feature names must be unique."
    )

    add_check(
        results,
        "Expected model feature count",
        len(MODEL_FEATURES),
        abs(len(MODEL_FEATURES) - 12),
        "Exactly twelve model features are required."
    )

    add_check(
        results,
        "Required model features exist",
        len(MODEL_FEATURES),
        len(
            set(MODEL_FEATURES)
            - set(df.columns)
        ),
        "All model inputs must exist."
    )

    add_check(
        results,
        "Target excluded from model inputs",
        len(MODEL_FEATURES),
        int(TARGET_COLUMN in MODEL_FEATURES),
        "Target must not enter model features."
    )

    forbidden_features = (
        set(MODEL_FEATURES)
        .intersection(EXCLUDED_MODEL_COLUMNS)
    )

    add_check(
        results,
        "Forbidden feature exclusion",
        len(MODEL_FEATURES),
        len(forbidden_features),
        "Identifiers and operational columns are excluded."
    )

    feature_overlap = (
        set(MODEL_CATEGORICAL_FEATURES)
        .intersection(MODEL_NUMERICAL_FEATURES)
    )

    add_check(
        results,
        "Categorical-numerical separation",
        len(MODEL_FEATURES),
        len(feature_overlap),
        "Feature types must not overlap."
    )

    configured_features = (
        set(MODEL_CATEGORICAL_FEATURES)
        | set(MODEL_NUMERICAL_FEATURES)
    )

    add_check(
        results,
        "Complete feature type coverage",
        len(MODEL_FEATURES),
        len(
            configured_features.symmetric_difference(
                MODEL_FEATURES
            )
        ),
        "Every model feature must have a defined type."
    )

    add_check(
        results,
        "Complete feature role coverage",
        len(df.columns),
        len(
            set(FINAL_FEATURE_ROLES)
            .symmetric_difference(df.columns)
        ),
        "Every dataset column must have a defined role."
    )

    included = feature_audit.loc[
        feature_audit["included_in_model"]
    ]

    allowed_availability = {
        "KNOWN",
        "KNOWN_IN_ADVANCE",
        "HISTORICAL",
        "CONDITIONAL"
    }

    add_check(
        results,
        "Model feature availability classification",
        len(included),
        (
            ~included["availability"]
            .isin(allowed_availability)
        ).sum(),
        "Future-only features cannot enter the model."
    )

    conditional_features = set(
        included.loc[
            included["availability"].eq(
                "CONDITIONAL"
            ),
            "feature"
        ]
    )

    add_check(
        results,
        "Conditional feature documentation",
        len(conditional_features),
        len(
            conditional_features.symmetric_difference(
                CONDITIONAL_MODEL_FEATURES
            )
        ),
        "Conditional features must be explicitly documented."
    )


# ==========================================
# VALIDATE HISTORICAL LEAKAGE EVIDENCE
# ==========================================

def validate_historical_evidence(
    history_report,
    results
):

    add_check(
        results,
        "Historical reconstruction status",
        1,
        int(
            history_report["overall_status"]
            != "PASSED"
        ),
        "Historical reconstruction must pass."
    )

    add_check(
        results,
        "Historical feature mismatches",
        1,
        history_report[
            "total_feature_mismatches"
        ],
        "Stored historical features must match past demand."
    )

    checks = history_report["checks"]

    for feature in FINAL_HISTORICAL_WINDOWS:

        expected_names = [
            f"historical: {feature}",
            f"model_ready: {feature}",
            f"Causality preservation: {feature}",
            f"Next-day response: {feature}"
        ]

        matching_checks = [
            check
            for check in checks
            if check["check_name"] in expected_names
        ]

        errors = (
            len(expected_names)
            - len(matching_checks)
        )

        errors += sum(
            check["status"] != "PASSED"
            for check in matching_checks
        )

        add_check(
            results,
            f"Past-only evidence: {feature}",
            len(expected_names),
            errors,
            "Reconstruction and causality evidence must pass."
        )


# ==========================================
# VALIDATE TEMPORAL LEAKAGE EVIDENCE
# ==========================================

def validate_temporal_evidence(
    df,
    split_report,
    results
):

    add_check(
        results,
        "Chronological split status",
        1,
        int(
            split_report["overall_status"]
            != "PASSED"
        ),
        "Chronological validation must pass."
    )

    add_check(
        results,
        "Random split prohibited",
        1,
        int(
            split_report["random_split_used"]
            is not False
        ),
        "Random splitting is not permitted."
    )

    add_check(
        results,
        "Test reservation protocol",
        1,
        int(
            split_report["test_set_reserved"]
            is not True
        ),
        "Test data must remain reserved."
    )

    train_end = pd.Timestamp(
        SPLIT_DATE_RANGES["train"]["end"]
    )

    validation_start = pd.Timestamp(
        SPLIT_DATE_RANGES["validation"]["start"]
    )

    validation_end = pd.Timestamp(
        SPLIT_DATE_RANGES["validation"]["end"]
    )

    test_start = pd.Timestamp(
        SPLIT_DATE_RANGES["test"]["start"]
    )

    add_check(
        results,
        "Training precedes validation",
        1,
        int(train_end >= validation_start),
        "Training must precede validation."
    )

    add_check(
        results,
        "Validation precedes testing",
        1,
        int(validation_end >= test_start),
        "Validation must precede testing."
    )

    train = df.loc[
        df["date"].between(
            pd.Timestamp(
                SPLIT_DATE_RANGES["train"]["start"]
            ),
            train_end
        )
    ].copy()

    add_check(
        results,
        "Training-only audit record count",
        len(train),
        abs(
            len(train)
            - EXPECTED_SPLIT_RECORDS["train"]
        ),
        "Statistical leakage checks use training data only."
    )

    return train


# ==========================================
# DIRECT TARGET DUPLICATION AUDIT
# ==========================================

def validate_target_duplication(
    train,
    results
):

    target = train[TARGET_COLUMN].to_numpy(
        dtype=float
    )

    for feature in MODEL_NUMERICAL_FEATURES:

        values = train[feature].to_numpy(
            dtype=float
        )

        identical = np.array_equal(
            values,
            target
        )

        add_check(
            results,
            f"No direct target duplication: {feature}",
            len(train),
            int(identical),
            "Feature must not be an exact copy of the target."
        )


# ==========================================
# TRAINING-ONLY CORRELATION AUDIT
# ==========================================

def calculate_correlations(train):

    records = []

    target = train[TARGET_COLUMN]

    for feature in MODEL_NUMERICAL_FEATURES:

        pearson = train[feature].corr(
            target,
            method="pearson"
        )

        spearman = train[feature].corr(
            target,
            method="spearman"
        )

        high_correlation = (
            pd.notna(pearson)
            and abs(pearson)
            >= FINAL_HIGH_CORRELATION_THRESHOLD
        )

        if high_correlation:

            if feature in FINAL_HISTORICAL_WINDOWS:

                assessment = (
                    "HIGH_CORRELATION_VERIFIED_HISTORY"
                )

            else:

                assessment = (
                    "HIGH_CORRELATION_REVIEW_REQUIRED"
                )

        else:

            assessment = "NORMAL_REVIEW"

        records.append({
            "feature": feature,
            "pearson_correlation": pearson,
            "spearman_correlation": spearman,
            "absolute_pearson_correlation": (
                abs(pearson)
            ),
            "high_correlation": bool(
                high_correlation
            ),
            "assessment": assessment
        })

    return pd.DataFrame(records).sort_values(
        "absolute_pearson_correlation",
        ascending=False
    ).reset_index(drop=True)


# ==========================================
# VERIFY FEATURE-TARGET SEPARATION
# ==========================================

def validate_model_matrix(
    train,
    results
):

    X_train = train[MODEL_FEATURES]

    y_train = train[TARGET_COLUMN]

    add_check(
        results,
        "Training feature matrix dimensions",
        len(X_train),
        int(
            X_train.shape
            != (len(train), 12)
        ),
        "Training matrix must contain twelve features."
    )

    add_check(
        results,
        "Training feature-target alignment",
        len(train),
        int(
            not X_train.index.equals(
                y_train.index
            )
        ),
        "Feature and target rows must align."
    )

    add_check(
        results,
        "Training feature missing values",
        len(X_train),
        X_train.isna().sum().sum(),
        "Training inputs must be complete."
    )

    add_check(
        results,
        "Training target missing values",
        len(y_train),
        y_train.isna().sum(),
        "Training targets must be complete."
    )

    numeric = X_train[
        MODEL_NUMERICAL_FEATURES
    ].to_numpy(dtype=float)

    add_check(
        results,
        "Training numerical feature finiteness",
        len(X_train),
        (~np.isfinite(numeric)).sum(),
        "Training numerical features must be finite."
    )

    add_check(
        results,
        "Training target finiteness",
        len(y_train),
        (
            ~np.isfinite(
                y_train.to_numpy(dtype=float)
            )
        ).sum(),
        "Training targets must be finite."
    )


# ==========================================
# SAVE AUDIT REPORTS
# ==========================================

def save_reports(
    results,
    feature_audit,
    correlations,
    source_hashes,
    train
):

    REPORTS_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    passed = sum(
        check["status"] == "PASSED"
        for check in results
    )

    failed = len(results) - passed

    high_corr_features = correlations.loc[
        correlations["high_correlation"],
        "feature"
    ].tolist()

    review_features = correlations.loc[
        correlations["assessment"].eq(
            "HIGH_CORRELATION_REVIEW_REQUIRED"
        ),
        "feature"
    ].tolist()

    if failed > 0:

        overall_status = "FAILED"

    elif review_features:

        overall_status = "REVIEW_REQUIRED"

    else:

        overall_status = "PASSED"

    report = {
        "project": "FoodBridge AI",

        "module": "NGO Demand Prediction",

        "stage": "Final Data Leakage Audit",

        "validated_at": datetime.now(
            timezone.utc
        ).isoformat(),

        "dataset_type": "SYNTHETIC",

        "forecast_protocol": FORECAST_PROTOCOL,

        "forecast_cutoff": FORECAST_CUTOFF,

        "forecast_horizon_days":
            FORECAST_HORIZON_DAYS,

        "source_checksums": source_hashes,

        "total_checks": len(results),

        "passed_checks": passed,

        "failed_checks": failed,

        "overall_status": overall_status,

        "model_feature_count":
            len(MODEL_FEATURES),

        "model_features": MODEL_FEATURES,

        "excluded_columns":
            EXCLUDED_MODEL_COLUMNS,

        "conditional_features":
            CONDITIONAL_MODEL_FEATURES,

        "beneficiary_assumption":
            BENEFICIARY_FEATURE_ASSUMPTION,

        "correlation_scope": "TRAIN_ONLY",

        "correlation_records": int(len(train)),

        "high_correlation_features":
            high_corr_features,

        "features_requiring_review":
            review_features,

        "test_metrics_calculated": False,

        "preprocessing_fitted": False,

        "model_trained": False,

        "production_readiness": (
            "CONDITIONAL_ON_FORECAST_TIME_FEATURE_AVAILABILITY"
        ),

        "checks": results
    }

    pd.DataFrame(results).to_csv(
        FINAL_LEAKAGE_CHECKS_PATH,
        index=False
    )

    feature_audit.to_csv(
        FINAL_FEATURE_AUDIT_PATH,
        index=False
    )

    correlations.to_csv(
        FINAL_CORRELATION_REPORT_PATH,
        index=False
    )

    with open(
        FINAL_LEAKAGE_REPORT_PATH,
        "w",
        encoding="utf-8"
    ) as file:

        json.dump(
            report,
            file,
            indent=4,
            allow_nan=False
        )

    logger.info(
        "Leakage report saved: %s",
        FINAL_LEAKAGE_REPORT_PATH
    )

    logger.info(
        "Leakage checks saved: %s",
        FINAL_LEAKAGE_CHECKS_PATH
    )

    logger.info(
        "Feature availability audit saved: %s",
        FINAL_FEATURE_AUDIT_PATH
    )

    logger.info(
        "Correlation report saved: %s",
        FINAL_CORRELATION_REPORT_PATH
    )

    return overall_status


# ==========================================
# MAIN EXECUTION
# ==========================================

def main():

    try:

        logger.info(
            "Starting final data leakage audit"
        )

        (
            df,
            history_report,
            split_report,
            source_hashes
        ) = load_datasets()

        results = []

        feature_audit = create_feature_audit()

        validate_feature_configuration(
            df,
            feature_audit,
            results
        )

        validate_historical_evidence(
            history_report,
            results
        )

        train = validate_temporal_evidence(
            df,
            split_report,
            results
        )

        validate_target_duplication(
            train,
            results
        )

        correlations = calculate_correlations(
            train
        )

        validate_model_matrix(
            train,
            results
        )

        for name, path in {
            "historical": GENERATED_DEMAND_PATH,
            "model_ready": MODEL_READY_DATASET_PATH
        }.items():

            add_check(
                results,
                f"Source preservation: {name}",
                1,
                int(
                    calculate_sha256(path)
                    != source_hashes[name]
                ),
                "Source dataset must remain unchanged."
            )

        print("\n" + "=" * 95)

        print(
            "FOODBRIDGE AI - FINAL DATA LEAKAGE AUDIT"
        )

        print("=" * 95)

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

        print("\nFEATURE AVAILABILITY AUDIT")

        print(
            feature_audit[
                [
                    "feature",
                    "role",
                    "availability",
                    "included_in_model"
                ]
            ].to_string(index=False)
        )

        print("\nTRAINING-ONLY CORRELATION ANALYSIS")

        print(
            correlations.round(6)
            .to_string(index=False)
        )

        status = save_reports(
            results,
            feature_audit,
            correlations,
            source_hashes,
            train
        )

        passed = sum(
            check["status"] == "PASSED"
            for check in results
        )

        failed = len(results) - passed

        print("\n" + "=" * 95)

        print("Total checks:", len(results))

        print("Passed:", passed)

        print("Failed:", failed)

        print("Overall status:", status)

        print("Correlation records:", len(train))

        print("Test metrics calculated: False")

        print("Model trained: False")

        print("=" * 95)

        return 0 if status == "PASSED" else 1

    except Exception:

        logger.exception(
            "Final data leakage audit failed."
        )

        return 1


if __name__ == "__main__":

    sys.exit(main())