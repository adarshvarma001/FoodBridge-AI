import json
import logging
import sys

from datetime import datetime, timezone

import pandas as pd

from src.config import (
    REPORTS_DIR,
    CALENDAR_REPORT_PATH,
    CALENDAR_MISMATCH_PATH,
    HOLIDAY_CONFLICT_PATH,
    WEEKEND_DAYS,
    TARGET_COLUMN
)

from src.validate_dataset import (
    load_datasets,
    validate_dataset
)

from src.validate_relationships import create_result


logger = logging.getLogger(__name__)


# ==========================================
# PREPARE CALENDAR DATA
# ==========================================

def prepare_calendar_data(demand_df, ngo_df):

    df = demand_df.copy()

    df["date"] = pd.to_datetime(
        df["date"],
        format="%Y-%m-%d",
        errors="raise"
    )

    state_mapping = ngo_df.set_index(
        "ngo_id"
    )["state"]

    df["state"] = df["ngo_id"].map(
        state_mapping
    )

    if df["state"].isna().any():

        raise ValueError(
            "Some NGO records have no valid state."
        )

    return df


# ==========================================
# RECONSTRUCT CALENDAR FEATURES
# ==========================================

def reconstruct_calendar_features(df):

    df = df.copy()

    df["calculated_day_of_week"] = (
        df["date"].dt.dayofweek
    )

    df["calculated_month"] = (
        df["date"].dt.month
    )

    df["calculated_is_weekend"] = (
        df["calculated_day_of_week"]
        .isin(WEEKEND_DAYS)
        .astype(int)
    )

    return df


# ==========================================
# CALENDAR RANGE VALIDATION
# ==========================================

def validate_calendar_ranges(df):

    results = []

    rules = {
        "day_of_week": df["day_of_week"].between(0, 6),

        "month": df["month"].between(1, 12),

        "is_weekend": df["is_weekend"].isin([0, 1]),

        "is_holiday": df["is_holiday"].isin([0, 1])
    }

    for column, valid_mask in rules.items():

        results.append(
            create_result(
                f"Valid {column} range",
                len(df),
                (~valid_mask).sum(),
                f"{column} must contain valid values."
            )
        )

    return results


# ==========================================
# CALENDAR FEATURE CONSISTENCY
# ==========================================

def validate_calendar_features(df):

    results = []
    mismatch_frames = []

    feature_mapping = {
        "day_of_week": "calculated_day_of_week",

        "month": "calculated_month",

        "is_weekend": "calculated_is_weekend"
    }

    for actual_column, calculated_column in (
        feature_mapping.items()
    ):

        invalid_mask = (
            df[actual_column]
            != df[calculated_column]
        )

        results.append(
            create_result(
                f"Calendar {actual_column} consistency",
                len(df),
                invalid_mask.sum(),
                "Stored value must match the date."
            )
        )

        if invalid_mask.any():

            mismatches = df.loc[
                invalid_mask,
                [
                    "ngo_id",
                    "date",
                    "city",
                    actual_column,
                    calculated_column
                ]
            ].copy()

            mismatches = mismatches.rename(
                columns={
                    actual_column: "stored_value",
                    calculated_column: "calculated_value"
                }
            )

            mismatches["feature"] = actual_column

            mismatch_frames.append(mismatches)

    return results, mismatch_frames


# ==========================================
# HOLIDAY CONSISTENCY VALIDATION
# ==========================================

def validate_holiday_consistency(df):

    results = []

    city_holidays = (
        df.groupby(
            ["state", "city", "date"]
        )["is_holiday"]
        .agg(
            total_records="size",
            unique_holiday_values="nunique",
            holiday_records="sum"
        )
        .reset_index()
    )

    city_holidays["non_holiday_records"] = (
        city_holidays["total_records"]
        - city_holidays["holiday_records"]
    )

    conflicts = city_holidays.loc[
        city_holidays["unique_holiday_values"] > 1
    ].copy()

    results.append(
        create_result(
            "City-date holiday consistency",
            len(city_holidays),
            len(conflicts),
            "NGOs in the same city and date must "
            "share the city-level holiday indicator."
        )
    )

    return results, conflicts


# ==========================================
# HOLIDAY DISTRIBUTION ANALYSIS
# ==========================================

def analyze_holidays(df):

    holiday_mask = df["is_holiday"] == 1

    national_date_summary = (
        df.groupby("date")["is_holiday"]
        .nunique()
    )

    state_date_summary = (
        df.groupby(
            ["state", "date"]
        )["is_holiday"]
        .nunique()
    )

    city_date_summary = (
        df.groupby(
            ["state", "city", "date"]
        )["is_holiday"]
        .nunique()
    )

    holidays_per_ngo = (
        df.groupby("ngo_id")["is_holiday"]
        .sum()
    )

    return {
        "total_holiday_records": int(
            holiday_mask.sum()
        ),

        "total_non_holiday_records": int(
            (~holiday_mask).sum()
        ),

        "holiday_record_percentage": round(
            float(holiday_mask.mean() * 100),
            4
        ),

        "dates_with_mixed_holiday_flags": int(
            (national_date_summary > 1).sum()
        ),

        "state_date_groups_with_mixed_flags": int(
            (state_date_summary > 1).sum()
        ),

        "city_date_groups_with_mixed_flags": int(
            (city_date_summary > 1).sum()
        ),

        "minimum_holidays_per_ngo": int(
            holidays_per_ngo.min()
        ),

        "maximum_holidays_per_ngo": int(
            holidays_per_ngo.max()
        ),

        "average_holidays_per_ngo": round(
            float(holidays_per_ngo.mean()),
            4
        )
    }


# ==========================================
# WEEKEND DISTRIBUTION ANALYSIS
# ==========================================

def analyze_weekends(df):

    weekend_mask = df["is_weekend"] == 1

    weekday_mask = df["is_weekend"] == 0

    return {
        "weekend_records": int(
            weekend_mask.sum()
        ),

        "weekday_records": int(
            weekday_mask.sum()
        ),

        "weekend_percentage": round(
            float(weekend_mask.mean() * 100),
            4
        ),

        "average_weekend_demand": (
            round(
                float(
                    df.loc[
                        weekend_mask,
                        TARGET_COLUMN
                    ].mean()
                ),
                4
            )
            if weekend_mask.any()
            else None
        ),

        "average_weekday_demand": (
            round(
                float(
                    df.loc[
                        weekday_mask,
                        TARGET_COLUMN
                    ].mean()
                ),
                4
            )
            if weekday_mask.any()
            else None
        )
    }


# ==========================================
# MONTHLY DEMAND ANALYSIS
# ==========================================

def analyze_monthly_demand(df):

    monthly_summary = (
        df.groupby("month")[TARGET_COLUMN]
        .agg(
            records="size",
            total_demand="sum",
            average_demand="mean",
            minimum_demand="min",
            maximum_demand="max"
        )
        .reset_index()
    )

    monthly_summary["average_demand"] = (
        monthly_summary["average_demand"]
        .round(4)
    )

    return monthly_summary.to_dict(
        orient="records"
    )


# ==========================================
# HOLIDAY DEMAND ANALYSIS
# ==========================================

def analyze_holiday_demand(df):

    summary = (
        df.groupby("is_holiday")[TARGET_COLUMN]
        .agg(
            records="size",
            average_demand="mean",
            total_demand="sum"
        )
        .reset_index()
    )

    summary["average_demand"] = (
        summary["average_demand"].round(4)
    )

    return summary.to_dict(
        orient="records"
    )


# ==========================================
# DISPLAY VALIDATION RESULTS
# ==========================================

def display_results(results, analysis):

    print("\n" + "=" * 85)
    print("FOODBRIDGE AI - CALENDAR VALIDATION")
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

        if isinstance(values, list):

            print(
                pd.DataFrame(values)
                .to_string(index=False)
            )

        else:

            for key, value in values.items():

                print(
                    f"{key.replace('_', ' ').title()}: "
                    f"{value}"
                )

    passed = sum(
        result["status"] == "PASSED"
        for result in results
    )

    print("\n" + "=" * 85)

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
# SAVE VALIDATION REPORTS
# ==========================================

def save_reports(
    results,
    analysis,
    mismatch_frames,
    holiday_conflicts
):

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
        "validation_stage": "Calendar and Temporal Consistency",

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
        CALENDAR_REPORT_PATH,
        "w",
        encoding="utf-8"
    ) as file:

        json.dump(
            report,
            file,
            indent=4,
            allow_nan=False
        )

    if mismatch_frames:

        mismatches = pd.concat(
            mismatch_frames,
            ignore_index=True
        )

    else:

        mismatches = pd.DataFrame(
            columns=[
                "ngo_id",
                "date",
                "city",
                "stored_value",
                "calculated_value",
                "feature"
            ]
        )

    mismatches.to_csv(
        CALENDAR_MISMATCH_PATH,
        index=False
    )

    holiday_conflicts.to_csv(
        HOLIDAY_CONFLICT_PATH,
        index=False
    )

    logger.info(
        "Calendar report saved: %s",
        CALENDAR_REPORT_PATH
    )

    logger.info(
        "Calendar mismatch report saved: %s",
        CALENDAR_MISMATCH_PATH
    )

    logger.info(
        "Holiday conflict report saved: %s",
        HOLIDAY_CONFLICT_PATH
    )


# ==========================================
# MAIN EXECUTION
# ==========================================

def main():

    try:

        logger.info(
            "Starting calendar validation"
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

        df = prepare_calendar_data(
            datasets["ngo_demand"],
            datasets["ngo_master"]
        )

        df = reconstruct_calendar_features(df)

        results = validate_calendar_ranges(df)

        calendar_results, mismatches = (
            validate_calendar_features(df)
        )

        results.extend(calendar_results)

        holiday_results, holiday_conflicts = (
            validate_holiday_consistency(df)
        )

        results.extend(holiday_results)

        analysis = {
            "holiday_distribution": (
                analyze_holidays(df)
            ),

            "weekend_distribution": (
                analyze_weekends(df)
            ),

            "monthly_demand": (
                analyze_monthly_demand(df)
            ),

            "holiday_demand": (
                analyze_holiday_demand(df)
            )
        }

        display_results(
            results,
            analysis
        )

        save_reports(
            results,
            analysis,
            mismatches,
            holiday_conflicts
        )

        if all(
            result["status"] == "PASSED"
            for result in results
        ):

            logger.info(
                "All calendar validation checks passed."
            )

            return 0

        logger.warning(
            "Calendar inconsistencies detected. "
            "Review the generated reports."
        )

        return 1

    except Exception:

        logger.exception(
            "Calendar validation failed."
        )

        return 1


if __name__ == "__main__":

    sys.exit(main())