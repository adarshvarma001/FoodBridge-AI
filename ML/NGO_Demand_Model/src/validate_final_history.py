import json
import logging
import sys

from datetime import datetime, timezone

import numpy as np
import pandas as pd

from src.config import (
    GENERATED_DEMAND_PATH,
    MODEL_READY_DATASET_PATH,
    FINAL_STRUCTURAL_REPORT_PATH,
    FINAL_HISTORY_REPORT_PATH,
    FINAL_HISTORY_CHECKS_PATH,
    FINAL_HISTORICAL_MISMATCH_PATH,
    FINAL_HISTORICAL_WINDOWS,
    FINAL_HISTORICAL_TOLERANCE,
    EXPECTED_FINAL_HISTORICAL_SHAPE,
    EXPECTED_FINAL_MODEL_READY_SHAPE,
    EXPECTED_NGO_COUNT,
    HISTORY_WARMUP_DAYS,
    REPORTS_DIR,
    TARGET_COLUMN
)

from src.validate_relationships import create_result


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S"
)

logger = logging.getLogger(__name__)

KEY_COLUMNS = ["ngo_id", "date"]


# ==========================================
# LOAD DATASETS
# ==========================================

def load_datasets():

    with open(
        FINAL_STRUCTURAL_REPORT_PATH,
        "r",
        encoding="utf-8"
    ) as file:

        structural_report = json.load(file)

    if structural_report["overall_status"] != "PASSED":

        raise ValueError(
            "Final structural validation must pass first."
        )

    historical = pd.read_csv(
        GENERATED_DEMAND_PATH
    )

    model_ready = pd.read_csv(
        MODEL_READY_DATASET_PATH
    )

    if historical.shape != EXPECTED_FINAL_HISTORICAL_SHAPE:

        raise ValueError(
            "Unexpected historical dataset dimensions."
        )

    if model_ready.shape != EXPECTED_FINAL_MODEL_READY_SHAPE:

        raise ValueError(
            "Unexpected model-ready dataset dimensions."
        )

    for df in [historical, model_ready]:

        df["date"] = pd.to_datetime(
            df["date"],
            format="%Y-%m-%d",
            errors="raise"
        )

        if df.duplicated(KEY_COLUMNS).any():

            raise ValueError(
                "Duplicate NGO-date records detected."
            )

    historical = historical.sort_values(
        KEY_COLUMNS
    ).reset_index(drop=True)

    model_ready = model_ready.sort_values(
        KEY_COLUMNS
    ).reset_index(drop=True)

    logger.info(
        "Historical dataset loaded: %s",
        historical.shape
    )

    logger.info(
        "Model-ready dataset loaded: %s",
        model_ready.shape
    )

    return historical, model_ready


# ==========================================
# VALIDATION RESULT HELPER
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
# RECONSTRUCT HISTORICAL FEATURES
# ==========================================

def reconstruct_historical_features(df):

    reconstructed = df[
        KEY_COLUMNS
    ].copy()

    grouped = df.groupby(
        "ngo_id",
        sort=False
    )[TARGET_COLUMN]

    # Previous day: exclude current demand.

    reconstructed["previous_day_demand"] = (
        grouped.shift(1)
    )

    # Previous week: shift before rolling.

    reconstructed["previous_week_avg_demand"] = (
        grouped.transform(
            lambda values: (
                values.shift(1)
                .rolling(
                    window=7,
                    min_periods=1
                )
                .mean()
            )
        )
    )

    # Previous month: shift before rolling.

    reconstructed["previous_month_avg_demand"] = (
        grouped.transform(
            lambda values: (
                values.shift(1)
                .rolling(
                    window=30,
                    min_periods=1
                )
                .mean()
            )
        )
    )

    return reconstructed


# ==========================================
# COMPARE FEATURE VALUES
# ==========================================

def compare_feature(
    actual,
    expected,
    tolerance
):

    actual_values = actual.to_numpy(
        dtype=float
    )

    expected_values = expected.to_numpy(
        dtype=float
    )

    matches = np.isclose(
        actual_values,
        expected_values,
        atol=tolerance,
        rtol=0,
        equal_nan=True
    )

    finite_mask = (
        np.isfinite(actual_values)
        & np.isfinite(expected_values)
    )

    differences = np.abs(
        actual_values[finite_mask]
        - expected_values[finite_mask]
    )

    statistics = {
        "records_checked": int(
            len(actual_values)
        ),

        "matching_records": int(
            matches.sum()
        ),

        "mismatched_records": int(
            (~matches).sum()
        ),

        "expected_missing_values": int(
            np.isnan(expected_values).sum()
        ),

        "actual_missing_values": int(
            np.isnan(actual_values).sum()
        ),

        "maximum_absolute_difference": (
            float(differences.max())
            if differences.size
            else 0.0
        ),

        "mean_absolute_difference": (
            float(differences.mean())
            if differences.size
            else 0.0
        ),

        "tolerance": float(tolerance)
    }

    return ~matches, statistics


# ==========================================
# VALIDATE RECONSTRUCTED FEATURES
# ==========================================

def validate_features(
    actual_df,
    reconstructed_df,
    dataset_name,
    results,
    mismatch_records
):

    feature_statistics = {}

    aligned = actual_df.merge(
        reconstructed_df,
        on=KEY_COLUMNS,
        how="left",
        suffixes=("", "_reconstructed"),
        validate="one_to_one",
        indicator=True
    )

    unmatched = aligned["_merge"].ne(
        "both"
    ).sum()

    add_check(
        results,
        f"{dataset_name}: reconstruction key alignment",
        len(aligned),
        unmatched,
        "Every record must have a reconstructed match."
    )

    for feature, window in (
        FINAL_HISTORICAL_WINDOWS.items()
    ):

        actual = aligned[feature]

        expected = aligned[
            feature + "_reconstructed"
        ]

        # Previous-day demand is an integer count.
        # Rolling averages are stored to two decimals.

        tolerance = (
            0.0
            if window == 1
            else FINAL_HISTORICAL_TOLERANCE
        )

        mismatch_mask, statistics = (
            compare_feature(
                actual,
                expected,
                tolerance
            )
        )

        feature_statistics[feature] = (
            statistics
        )

        add_check(
            results,
            f"{dataset_name}: {feature}",
            len(aligned),
            statistics["mismatched_records"],
            "Stored historical values must match reconstruction."
        )

        if mismatch_mask.any():

            mismatches = aligned.loc[
                mismatch_mask,
                KEY_COLUMNS
            ].copy()

            mismatches["dataset"] = (
                dataset_name
            )

            mismatches["feature"] = feature

            mismatches["actual_value"] = (
                actual.loc[mismatch_mask]
                .to_numpy()
            )

            mismatches["expected_value"] = (
                expected.loc[mismatch_mask]
                .to_numpy()
            )

            mismatches["absolute_difference"] = (
                mismatches["actual_value"]
                - mismatches["expected_value"]
            ).abs()

            mismatch_records.append(
                mismatches
            )

    return feature_statistics


# ==========================================
# VALIDATE TEMPORAL CONTINUITY
# ==========================================

def validate_temporal_continuity(
    historical,
    results
):

    date_differences = (
        historical.groupby("ngo_id")["date"]
        .diff()
        .dt.days
    )

    invalid_gaps = (
        date_differences.notna()
        & date_differences.ne(1)
    )

    add_check(
        results,
        "Continuous daily NGO history",
        len(historical),
        invalid_gaps.sum(),
        "Historical windows require consecutive daily records."
    )


# ==========================================
# VALIDATE HISTORICAL WINDOW AVAILABILITY
# ==========================================

def validate_window_availability(
    historical,
    model_ready,
    results
):

    history_days = (
        historical.groupby("ngo_id")
        .cumcount()
    )

    first_day = history_days.eq(0)

    add_check(
        results,
        "First-day NGO records",
        len(historical),
        abs(
            first_day.sum()
            - EXPECTED_NGO_COUNT
        ),
        "Each NGO must have exactly one first-day record."
    )

    window_summary = {}

    for feature, window in (
        FINAL_HISTORICAL_WINDOWS.items()
    ):

        actual_missing = (
            historical[feature].isna()
        )

        incorrect_missing = (
            actual_missing != first_day
        )

        add_check(
            results,
            f"Correct initial missing values: {feature}",
            len(historical),
            incorrect_missing.sum(),
            "Only the first day may have missing lag values."
        )

        window_summary[feature] = {
            "window_days": int(window),

            "records_without_full_window": int(
                (history_days < window).sum()
            ),

            "records_with_full_window": int(
                (history_days >= window).sum()
            )
        }

    eligible_history = historical.loc[
        history_days >= HISTORY_WARMUP_DAYS,
        KEY_COLUMNS
    ].copy()

    ready_keys = model_ready[
        KEY_COLUMNS
    ].copy()

    eligible_history = (
        eligible_history.reset_index(drop=True)
    )

    ready_keys = (
        ready_keys.reset_index(drop=True)
    )

    add_check(
        results,
        "Model-ready full historical windows",
        len(model_ready),
        int(
            not eligible_history.equals(
                ready_keys
            )
        ),
        "Every model-ready record must have 30 prior days."
    )

    add_check(
        results,
        "Model-ready historical missing values",
        len(model_ready),
        model_ready[
            list(FINAL_HISTORICAL_WINDOWS)
        ].isna().sum().sum(),
        "All model-ready lag features must be available."
    )

    return window_summary


# ==========================================
# TEST HISTORICAL CAUSALITY
# ==========================================

def validate_causality(
    historical,
    reconstructed,
    results
):

    # Modify demand on one selected date.
    # Earlier features and same-day features
    # must remain unchanged.

    modified = historical.copy()

    selected_date = (
        historical["date"].min()
        + pd.Timedelta(days=60)
    )

    changed_rows = modified["date"].eq(
        selected_date
    )

    if changed_rows.sum() != EXPECTED_NGO_COUNT:

        raise ValueError(
            "Unexpected causality test record count."
        )

    modified.loc[
        changed_rows,
        TARGET_COLUMN
    ] += 1000

    modified_features = (
        reconstruct_historical_features(
            modified
        )
    )

    past_and_current = (
        historical["date"] <= selected_date
    )

    next_day = historical["date"].eq(
        selected_date + pd.Timedelta(days=1)
    )

    for feature in FINAL_HISTORICAL_WINDOWS:

        original = reconstructed.loc[
            past_and_current,
            feature
        ]

        changed = modified_features.loc[
            past_and_current,
            feature
        ]

        mismatch_mask, statistics = (
            compare_feature(
                original,
                changed,
                tolerance=0.0
            )
        )

        add_check(
            results,
            f"Causality preservation: {feature}",
            len(original),
            statistics["mismatched_records"],
            "Changing current demand must not affect current or past features."
        )

    # Confirm that the change becomes visible
    # on the following day.

    for feature, window in (
        FINAL_HISTORICAL_WINDOWS.items()
    ):

        difference = (
            modified_features.loc[
                next_day,
                feature
            ]
            - reconstructed.loc[
                next_day,
                feature
            ]
        )

        expected_difference = 1000 / window

        invalid = ~np.isclose(
            difference.to_numpy(),
            expected_difference,
            atol=1e-8,
            rtol=0
        )

        add_check(
            results,
            f"Next-day response: {feature}",
            len(difference),
            invalid.sum(),
            "Historical features must respond only after demand becomes known."
        )

    return {
        "modified_date": (
            selected_date.strftime("%Y-%m-%d")
        ),

        "modified_records": int(
            changed_rows.sum()
        ),

        "demand_increment": 1000,

        "source_dataset_modified": False
    }


# ==========================================
# SAVE VALIDATION REPORTS
# ==========================================

def save_reports(
    results,
    statistics,
    window_summary,
    causality_summary,
    mismatch_records
):

    REPORTS_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    passed = sum(
        result["status"] == "PASSED"
        for result in results
    )

    failed = len(results) - passed

    if mismatch_records:

        mismatch_df = pd.concat(
            mismatch_records,
            ignore_index=True
        )

    else:

        mismatch_df = pd.DataFrame(
            columns=[
                "ngo_id",
                "date",
                "dataset",
                "feature",
                "actual_value",
                "expected_value",
                "absolute_difference"
            ]
        )

    report = {
        "project": "FoodBridge AI",

        "module": "NGO Demand Prediction",

        "stage": "Final Historical Reconstruction",

        "validated_at": datetime.now(
            timezone.utc
        ).isoformat(),

        "total_checks": len(results),

        "passed_checks": passed,

        "failed_checks": failed,

        "overall_status": (
            "PASSED"
            if failed == 0
            else "FAILED"
        ),

        "historical_windows":
            FINAL_HISTORICAL_WINDOWS,

        "feature_statistics":
            statistics,

        "window_availability":
            window_summary,

        "causality_test":
            causality_summary,

        "total_feature_mismatches":
            int(len(mismatch_df)),

        "checks": results
    }

    pd.DataFrame(results).to_csv(
        FINAL_HISTORY_CHECKS_PATH,
        index=False
    )

    mismatch_df.to_csv(
        FINAL_HISTORICAL_MISMATCH_PATH,
        index=False
    )

    with open(
        FINAL_HISTORY_REPORT_PATH,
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
        "Historical report saved: %s",
        FINAL_HISTORY_REPORT_PATH
    )

    logger.info(
        "Validation checks saved: %s",
        FINAL_HISTORY_CHECKS_PATH
    )

    logger.info(
        "Mismatch report saved: %s",
        FINAL_HISTORICAL_MISMATCH_PATH
    )


# ==========================================
# MAIN EXECUTION
# ==========================================

def main():

    try:

        logger.info(
            "Starting final historical reconstruction"
        )

        historical, model_ready = (
            load_datasets()
        )

        results = []

        mismatch_records = []

        validate_temporal_continuity(
            historical,
            results
        )

        reconstructed = (
            reconstruct_historical_features(
                historical
            )
        )

        historical_statistics = (
            validate_features(
                historical,
                reconstructed,
                "historical",
                results,
                mismatch_records
            )
        )

        model_ready_statistics = (
            validate_features(
                model_ready,
                reconstructed,
                "model_ready",
                results,
                mismatch_records
            )
        )

        window_summary = (
            validate_window_availability(
                historical,
                model_ready,
                results
            )
        )

        causality_summary = (
            validate_causality(
                historical,
                reconstructed,
                results
            )
        )

        statistics = {
            "historical":
                historical_statistics,

            "model_ready":
                model_ready_statistics
        }

        print("\n" + "=" * 95)

        print(
            "FOODBRIDGE AI - FINAL HISTORICAL RECONSTRUCTION"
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

        print("\nFEATURE RECONSTRUCTION SUMMARY")

        for dataset_name, features in (
            statistics.items()
        ):

            print(f"\n{dataset_name.upper()}")

            summary = (
                pd.DataFrame(features)
                .T
                .reset_index()
                .rename(
                    columns={
                        "index": "feature"
                    }
                )
            )

            print(
                summary.round(8)
                .to_string(index=False)
            )

        print("\nHISTORICAL WINDOW AVAILABILITY")

        print(
            pd.DataFrame(window_summary)
            .T
            .to_string()
        )

        print("\nCAUSALITY TEST")

        print(
            json.dumps(
                causality_summary,
                indent=4
            )
        )

        passed = sum(
            result["status"] == "PASSED"
            for result in results
        )

        failed = len(results) - passed

        print("\n" + "=" * 95)

        print("Total checks:", len(results))

        print("Passed:", passed)

        print("Failed:", failed)

        print(
            "Overall status:",
            "PASSED" if failed == 0 else "FAILED"
        )

        print("=" * 95)

        save_reports(
            results,
            statistics,
            window_summary,
            causality_summary,
            mismatch_records
        )

        return 0 if failed == 0 else 1

    except Exception:

        logger.exception(
            "Final historical reconstruction failed."
        )

        return 1


if __name__ == "__main__":

    sys.exit(main())