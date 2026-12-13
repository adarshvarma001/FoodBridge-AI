import json
import logging
import sys

from datetime import datetime, timezone

import numpy as np
import pandas as pd

from src.config import (
    REPORTS_DIR,
    HISTORICAL_REPORT_PATH,
    HISTORICAL_MISMATCH_PATH,
    HISTORICAL_START_DATE,
    HISTORICAL_END_DATE,
    EXPECTED_DAYS_PER_NGO,
    HISTORICAL_TOLERANCE,
    HISTORICAL_FEATURES,
    WEEKLY_WINDOW,
    MONTHLY_WINDOW,
    TARGET_COLUMN
)

from src.validate_dataset import (
    load_datasets,
    validate_dataset
)

from src.validate_relationships import create_result


logger = logging.getLogger(__name__)


# ==========================================
# PREPARE HISTORICAL DATA
# ==========================================

def prepare_history(demand_df):

    df = demand_df.copy()

    df["date"] = pd.to_datetime(
        df["date"],
        format="%Y-%m-%d",
        errors="raise"
    )

    df = df.sort_values(
        ["ngo_id", "date"]
    ).reset_index(drop=True)

    return df


# ==========================================
# DATE RANGE VALIDATION
# ==========================================

def validate_date_range(df):

    start_date = pd.Timestamp(
        HISTORICAL_START_DATE
    )

    end_date = pd.Timestamp(
        HISTORICAL_END_DATE
    )

    invalid_dates = (
        (df["date"] < start_date)
        | (df["date"] > end_date)
    )

    return create_result(
        "Historical date range",
        len(df),
        invalid_dates.sum(),
        "Dates must be within the expected period."
    )


# ==========================================
# DAILY RECORD COUNT VALIDATION
# ==========================================

def validate_record_counts(df, ngo_df):

    counts = df.groupby("ngo_id").size()

    counts = counts.reindex(
        ngo_df["ngo_id"],
        fill_value=0
    )

    invalid_count = (
        counts != EXPECTED_DAYS_PER_NGO
    ).sum()

    return create_result(
        "Daily records per NGO",
        len(ngo_df),
        invalid_count,
        "Each NGO must contain 365 daily records."
    )


# ==========================================
# MISSING DATE VALIDATION
# ==========================================

def validate_missing_dates(df, ngo_df):

    expected_dates = pd.date_range(
        HISTORICAL_START_DATE,
        HISTORICAL_END_DATE,
        freq="D"
    )

    expected_index = pd.MultiIndex.from_product(
        [
            ngo_df["ngo_id"],
            expected_dates
        ],
        names=["ngo_id", "date"]
    )

    actual_index = pd.MultiIndex.from_frame(
        df[["ngo_id", "date"]]
    )

    missing_dates = expected_index.difference(
        actual_index
    )

    return create_result(
        "Missing historical dates",
        len(expected_index),
        len(missing_dates),
        "Every NGO must have a record for every date."
    )


# ==========================================
# DATE CONTINUITY VALIDATION
# ==========================================

def validate_date_continuity(df):

    differences = df.groupby(
        "ngo_id"
    )["date"].diff()

    valid_differences = differences.dropna()

    invalid_count = (
        valid_differences != pd.Timedelta(days=1)
    ).sum()

    return create_result(
        "Daily date continuity",
        len(valid_differences),
        invalid_count,
        "Consecutive records must be one day apart."
    )


# ==========================================
# NUMERICAL RANGE VALIDATION
# ==========================================

def validate_numeric_ranges(df):

    results = []

    columns = [
        TARGET_COLUMN,
        *HISTORICAL_FEATURES,
        "available_food_stock",
        "days_since_last_donation",
        "current_beneficiaries"
    ]

    for column in columns:

        invalid_mask = (
            (df[column] < 0)
            | ~np.isfinite(df[column])
        )

        results.append(
            create_result(
                f"Nonnegative {column}",
                len(df),
                invalid_mask.sum(),
                f"{column} must be finite and nonnegative."
            )
        )

    invalid_capacity = (
        df["daily_capacity_meals"] <= 0
    )

    results.append(
        create_result(
            "Positive daily capacity",
            len(df),
            invalid_capacity.sum(),
            "Daily capacity must be greater than zero."
        )
    )

    return results


# ==========================================
# RECONSTRUCT HISTORICAL FEATURES
# ==========================================

def reconstruct_historical_features(df):

    df = df.copy()

    grouped = df.groupby(
        "ngo_id",
        sort=False
    )[TARGET_COLUMN]

    df["calculated_previous_day"] = (
        grouped.shift(1)
    )

    df["calculated_weekly_average"] = (
        grouped.transform(
            lambda series: series.shift(1).rolling(
                window=WEEKLY_WINDOW,
                min_periods=1
            ).mean()
        )
    )

    df["calculated_monthly_average"] = (
        grouped.transform(
            lambda series: series.shift(1).rolling(
                window=MONTHLY_WINDOW,
                min_periods=1
            ).mean()
        )
    )

    df["available_history_days"] = (
        df.groupby("ngo_id").cumcount()
    )

    return df


# ==========================================
# COMPARE HISTORICAL FEATURES
# ==========================================

def validate_historical_features(df):

    results = []
    mismatch_frames = []

    feature_mapping = {
        "previous_day_demand":
            "calculated_previous_day",

        "previous_week_avg_demand":
            "calculated_weekly_average",

        "previous_month_avg_demand":
            "calculated_monthly_average"
    }

    for actual_column, calculated_column in (
        feature_mapping.items()
    ):

        valid_mask = df[
            calculated_column
        ].notna()

        actual_values = df.loc[
            valid_mask,
            actual_column
        ]

        calculated_values = df.loc[
            valid_mask,
            calculated_column
        ]

        differences = (
            actual_values - calculated_values
        ).abs()

        mismatch_mask = (
            differences > HISTORICAL_TOLERANCE
        )

        mismatch_count = int(
            mismatch_mask.sum()
        )

        checked_count = int(
            valid_mask.sum()
        )

        result = create_result(
            f"Historical {actual_column}",
            checked_count,
            mismatch_count,
            "Stored feature must match preceding demand."
        )

        result["excluded_records"] = int(
            (~valid_mask).sum()
        )

        result["maximum_absolute_error"] = (
            float(differences.max())
            if checked_count > 0
            else None
        )

        result["mean_absolute_error"] = (
            float(differences.mean())
            if checked_count > 0
            else None
        )

        result["match_percentage"] = (
            round(
                100 * (
                    checked_count - mismatch_count
                ) / checked_count,
                4
            )
            if checked_count > 0
            else None
        )

        results.append(result)

        if mismatch_count > 0:

            mismatches = df.loc[
                differences[mismatch_mask].index,
                [
                    "ngo_id",
                    "date",
                    actual_column,
                    calculated_column,
                    "available_history_days"
                ]
            ].copy()

            mismatches = mismatches.rename(
                columns={
                    actual_column: "stored_value",
                    calculated_column: "calculated_value"
                }
            )

            mismatches["feature"] = actual_column

            mismatches["absolute_error"] = (
                mismatches["stored_value"]
                - mismatches["calculated_value"]
            ).abs()

            mismatch_frames.append(mismatches)

    return results, mismatch_frames


# ==========================================
# INITIAL HISTORY ANALYSIS
# ==========================================

def analyze_initial_history(df):

    return {
        "first_day_records": int(
            (df["available_history_days"] == 0).sum()
        ),

        "records_without_full_week_history": int(
            (
                df["available_history_days"]
                < WEEKLY_WINDOW
            ).sum()
        ),

        "records_without_full_month_history": int(
            (
                df["available_history_days"]
                < MONTHLY_WINDOW
            ).sum()
        ),

        "records_with_full_month_history": int(
            (
                df["available_history_days"]
                >= MONTHLY_WINDOW
            ).sum()
        )
    }


# ==========================================
# DEMAND DISTRIBUTION ANALYSIS
# ==========================================

def analyze_demand_distribution(df):

    demand = df[TARGET_COLUMN]

    return {
        "minimum": int(demand.min()),
        "maximum": int(demand.max()),
        "mean": round(float(demand.mean()), 4),
        "median": round(float(demand.median()), 4),
        "standard_deviation": round(
            float(demand.std()),
            4
        ),
        "25th_percentile": float(
            demand.quantile(0.25)
        ),
        "75th_percentile": float(
            demand.quantile(0.75)
        ),
        "zero_demand_records": int(
            (demand == 0).sum()
        ),
        "total_demand_meals": int(demand.sum())
    }


# ==========================================
# DEMAND AND CAPACITY ANALYSIS
# ==========================================

def analyze_capacity(df):

    exceeds_capacity = (
        df[TARGET_COLUMN]
        > df["daily_capacity_meals"]
    )

    excess_demand = (
        df[TARGET_COLUMN]
        - df["daily_capacity_meals"]
    ).clip(lower=0)

    return {
        "records_exceeding_capacity": int(
            exceeds_capacity.sum()
        ),

        "percentage_exceeding_capacity": round(
            float(exceeds_capacity.mean() * 100),
            4
        ),

        "total_demand_beyond_capacity": int(
            excess_demand.sum()
        ),

        "maximum_daily_capacity": int(
            df["daily_capacity_meals"].max()
        ),

        "average_daily_capacity": round(
            float(df["daily_capacity_meals"].mean()),
            4
        )
    }


# ==========================================
# FOOD STOCK ANALYSIS
# ==========================================

def analyze_food_stock(df):

    stock_exceeds_demand = (
        df["available_food_stock"]
        > df[TARGET_COLUMN]
    )

    return {
        "minimum_stock": float(
            df["available_food_stock"].min()
        ),

        "maximum_stock": float(
            df["available_food_stock"].max()
        ),

        "average_stock": round(
            float(df["available_food_stock"].mean()),
            4
        ),

        "records_stock_exceeds_demand": int(
            stock_exceeds_demand.sum()
        ),

        "percentage_stock_exceeds_demand": round(
            float(stock_exceeds_demand.mean() * 100),
            4
        ),

        "zero_stock_records": int(
            (df["available_food_stock"] == 0).sum()
        )
    }


# ==========================================
# DISPLAY RESULTS
# ==========================================

def display_results(results, analysis):

    print("\n" + "=" * 85)
    print("FOODBRIDGE AI - HISTORICAL DEMAND VALIDATION")
    print("=" * 85)

    summary = pd.DataFrame(results)

    print(
        summary[
            [
                "check_name",
                "records_checked",
                "error_count",
                "status"
            ]
        ].to_string(index=False)
    )

    for section, values in analysis.items():

        print("\n" + "-" * 85)

        print(
            section.replace("_", " ").upper()
        )

        print("-" * 85)

        for key, value in values.items():

            print(
                f"{key.replace('_', ' ').title()}: "
                f"{value}"
            )

    print("\n" + "=" * 85)

    passed = sum(
        result["status"] == "PASSED"
        for result in results
    )

    print("Total checks:", len(results))
    print("Passed:", passed)
    print("Failed:", len(results) - passed)

    print(
        "Total detected errors:",
        sum(
            result["error_count"]
            for result in results
        )
    )

    print("=" * 85)


# ==========================================
# SAVE VALIDATION REPORT
# ==========================================

def save_report(results, analysis, mismatch_frames):

    REPORTS_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    passed = sum(
        result["status"] == "PASSED"
        for result in results
    )

    report = {
        "project": "FoodBridge AI",
        "module": "NGO Demand Prediction",
        "validation_stage": "Historical Demand",
        "generated_at": datetime.now(
            timezone.utc
        ).isoformat(),

        "total_checks": len(results),
        "passed_checks": passed,
        "failed_checks": len(results) - passed,

        "overall_status": (
            "PASSED"
            if passed == len(results)
            else "FAILED"
        ),

        "checks": results,
        "analysis": analysis
    }

    with open(
        HISTORICAL_REPORT_PATH,
        "w",
        encoding="utf-8"
    ) as file:

        json.dump(
            report,
            file,
            indent=4,
            allow_nan=False
        )

    mismatch_columns = [
        "ngo_id",
        "date",
        "stored_value",
        "calculated_value",
        "available_history_days",
        "feature",
        "absolute_error"
    ]

    if mismatch_frames:

        mismatches = pd.concat(
            mismatch_frames,
            ignore_index=True
        )

    else:

        mismatches = pd.DataFrame(
            columns=mismatch_columns
        )

    mismatches.to_csv(
        HISTORICAL_MISMATCH_PATH,
        index=False
    )

    logger.info(
        "Historical report saved: %s",
        HISTORICAL_REPORT_PATH
    )

    logger.info(
        "Mismatch report saved: %s",
        HISTORICAL_MISMATCH_PATH
    )


# ==========================================
# MAIN EXECUTION
# ==========================================

def main():

    try:

        logger.info(
            "Starting historical demand validation"
        )

        datasets = load_datasets()

        for name, dataset in datasets.items():

            if validate_dataset(
                name,
                dataset
            )["status"] != "PASSED":

                raise ValueError(
                    f"Schema validation failed: {name}"
                )

        ngo_df = datasets["ngo_master"]

        df = prepare_history(
            datasets["ngo_demand"]
        )

        results = [
            validate_date_range(df),
            validate_record_counts(df, ngo_df),
            validate_missing_dates(df, ngo_df),
            validate_date_continuity(df)
        ]

        results.extend(
            validate_numeric_ranges(df)
        )

        # Historical rolling windows require
        # continuous daily records.

        if any(
            result["status"] == "FAILED"
            for result in results[:4]
        ):

            analysis = {
                "historical_feature_validation": {
                    "status": "SKIPPED",
                    "reason": "Invalid historical timeline"
                }
            }

            display_results(results, analysis)

            save_report(results, analysis, [])

            return 1

        df = reconstruct_historical_features(df)

        historical_results, mismatches = (
            validate_historical_features(df)
        )

        results.extend(historical_results)

        analysis = {
            "dataset_overview": {
                "total_records": len(df),
                "unique_ngos": int(
                    df["ngo_id"].nunique()
                ),
                "start_date": str(
                    df["date"].min().date()
                ),
                "end_date": str(
                    df["date"].max().date()
                )
            },

            "initial_history": (
                analyze_initial_history(df)
            ),

            "demand_distribution": (
                analyze_demand_distribution(df)
            ),

            "capacity_analysis": (
                analyze_capacity(df)
            ),

            "food_stock_analysis": (
                analyze_food_stock(df)
            )
        }

        display_results(results, analysis)

        save_report(
            results,
            analysis,
            mismatches
        )

        if all(
            result["status"] == "PASSED"
            for result in results
        ):

            logger.info(
                "All historical validation checks passed."
            )

            return 0

        logger.warning(
            "Historical inconsistencies detected. "
            "Review the generated reports."
        )

        return 1

    except Exception:

        logger.exception(
            "Historical validation failed."
        )

        return 1


if __name__ == "__main__":

    sys.exit(main())