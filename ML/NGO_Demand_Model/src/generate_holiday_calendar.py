import json
import logging
import sys

from datetime import datetime, timezone

import holidays
import pandas as pd

from src.config import (
    DATASET_PATHS,
    PROCESSED_DATA_DIR,
    REPORTS_DIR,
    HOLIDAY_CALENDAR_PATH,
    HOLIDAY_CALENDAR_REPORT_PATH,
    HOLIDAY_COUNTRY_CODE,
    HOLIDAY_YEARS,
    HOLIDAY_CALENDAR_COLUMNS,
    STATE_HOLIDAY_CODES,
    GENERATION_START_DATE,
    GENERATION_END_DATE,
    EXPECTED_HOLIDAY_CALENDAR_RECORDS,
    EXPECTED_CITY_COUNT,
    EXPECTED_GENERATED_DAYS,
    WEEKEND_DAYS
)

from src.validate_relationships import create_result


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S"
)

logger = logging.getLogger(__name__)


# ==========================================
# LOAD CITY MASTER
# ==========================================

def load_city_master():

    df = pd.read_csv(
        DATASET_PATHS["city_master"]
    )

    required_columns = [
        "city_id",
        "city",
        "state"
    ]

    if not set(required_columns).issubset(df.columns):

        raise ValueError(
            "City master is missing required columns."
        )

    if df[required_columns].isna().any().any():

        raise ValueError(
            "City master contains missing identifiers."
        )

    if df["city_id"].duplicated().any():

        raise ValueError(
            "Duplicate city identifiers detected."
        )

    if len(df) != EXPECTED_CITY_COUNT:

        raise ValueError(
            "Unexpected number of cities."
        )

    logger.info(
        "City master loaded: %s cities",
        len(df)
    )

    return df


# ==========================================
# LOAD NATIONAL AND REGIONAL CALENDARS
# ==========================================

def load_holiday_calendars(city_df):

    national_calendar = holidays.country_holidays(
        HOLIDAY_COUNTRY_CODE,
        years=HOLIDAY_YEARS,
        language="en"
    )

    supported_codes = set(
        national_calendar.subdivisions
    )

    regional_calendars = {}

    for state in sorted(city_df["state"].unique()):

        state_code = STATE_HOLIDAY_CODES.get(state)

        if state_code is None:

            raise ValueError(
                f"No holiday code configured for: {state}"
            )

        if state_code not in supported_codes:

            raise ValueError(
                f"Unsupported holiday subdivision: "
                f"{state} ({state_code}). "
                f"Supported codes: {sorted(supported_codes)}"
            )

        regional_calendars[state] = (
            holidays.country_holidays(
                HOLIDAY_COUNTRY_CODE,
                subdiv=state_code,
                years=HOLIDAY_YEARS,
                language="en"
            )
        )

        logger.info(
            "Regional calendar loaded: %s (%s)",
            state,
            state_code
        )

    return national_calendar, regional_calendars


# ==========================================
# DETERMINE HOLIDAY INFORMATION
# ==========================================

def get_holiday_information(
    date,
    national_calendar,
    regional_calendar
):

    calendar_date = date.date()

    national_names = set(
        national_calendar.get_list(calendar_date)
    )

    regional_names = set(
        regional_calendar.get_list(calendar_date)
    )

    # Regional calendars can also contain
    # national holidays.

    regional_only = (
        regional_names - national_names
    )

    all_names = (
        national_names | regional_names
    )

    if national_names and regional_only:

        holiday_type = "BOTH"

    elif national_names:

        holiday_type = "NATIONAL"

    elif regional_only:

        holiday_type = "REGIONAL"

    else:

        holiday_type = "NONE"

    return {
        "is_holiday": int(bool(all_names)),

        "holiday_name": (
            "; ".join(sorted(all_names))
            if all_names
            else "NONE"
        ),

        "holiday_type": holiday_type
    }


# ==========================================
# GENERATE COMPLETE DAILY CALENDAR
# ==========================================

def generate_calendar(
    city_df,
    national_calendar,
    regional_calendars
):

    dates = pd.date_range(
        start=GENERATION_START_DATE,
        end=GENERATION_END_DATE,
        freq="D"
    )

    records = []

    for city in city_df.itertuples(index=False):

        regional_calendar = (
            regional_calendars[city.state]
        )

        for date in dates:

            holiday_information = (
                get_holiday_information(
                    date,
                    national_calendar,
                    regional_calendar
                )
            )

            records.append({
                "date": date.strftime("%Y-%m-%d"),

                "city_id": city.city_id,

                "city": city.city,

                "state": city.state,

                "day_of_week": date.dayofweek,

                "month": date.month,

                "is_weekend": int(
                    date.dayofweek in WEEKEND_DAYS
                ),

                **holiday_information
            })

    df = pd.DataFrame(
        records,
        columns=HOLIDAY_CALENDAR_COLUMNS
    )

    df = df.sort_values(
        ["city_id", "date"]
    ).reset_index(drop=True)

    return df


# ==========================================
# VALIDATE GENERATED CALENDAR
# ==========================================

def validate_calendar(df, city_df):

    results = []

    dates = pd.to_datetime(
        df["date"],
        format="%Y-%m-%d",
        errors="raise"
    )

    results.append(
        create_result(
            "Expected calendar records",
            len(df),
            abs(
                len(df)
                - EXPECTED_HOLIDAY_CALENDAR_RECORDS
            ),
            "Calendar must contain all expected records."
        )
    )

    results.append(
        create_result(
            "Missing values",
            len(df),
            df.isna().sum().sum(),
            "Calendar must not contain missing values."
        )
    )

    results.append(
        create_result(
            "Duplicate primary keys",
            len(df),
            df.duplicated(
                ["city_id", "date"]
            ).sum(),
            "City and date must be unique."
        )
    )

    results.append(
        create_result(
            "Valid city foreign keys",
            len(df),
            (~df["city_id"].isin(
                city_df["city_id"]
            )).sum(),
            "Every city must exist in city master."
        )
    )

    city_counts = (
        df.groupby("city_id")
        .size()
        .reindex(
            city_df["city_id"],
            fill_value=0
        )
    )

    results.append(
        create_result(
            "Complete city calendars",
            len(city_df),
            (
                city_counts
                != EXPECTED_GENERATED_DAYS
            ).sum(),
            "Every city must contain 1096 days."
        )
    )

    expected_dates = pd.date_range(
        GENERATION_START_DATE,
        GENERATION_END_DATE,
        freq="D"
    )

    expected_index = pd.MultiIndex.from_product(
        [
            city_df["city_id"],
            expected_dates
        ]
    )

    actual_index = pd.MultiIndex.from_arrays(
        [
            df["city_id"],
            dates
        ]
    )

    results.append(
        create_result(
            "Missing city-date combinations",
            len(expected_index),
            len(
                expected_index.difference(
                    actual_index
                )
            ),
            "Every expected city-date must exist."
        )
    )

    results.append(
        create_result(
            "Day-of-week consistency",
            len(df),
            (
                df["day_of_week"]
                != dates.dt.dayofweek
            ).sum(),
            "Weekday must match calendar date."
        )
    )

    results.append(
        create_result(
            "Month consistency",
            len(df),
            (
                df["month"]
                != dates.dt.month
            ).sum(),
            "Month must match calendar date."
        )
    )

    expected_weekend = (
        dates.dt.dayofweek
        .isin(WEEKEND_DAYS)
        .astype(int)
    )

    results.append(
        create_result(
            "Weekend consistency",
            len(df),
            (
                df["is_weekend"]
                != expected_weekend
            ).sum(),
            "Weekend must match calendar date."
        )
    )

    results.append(
        create_result(
            "Binary holiday indicator",
            len(df),
            (
                ~df["is_holiday"].isin([0, 1])
            ).sum(),
            "Holiday flag must be zero or one."
        )
    )

    valid_types = [
        "NATIONAL",
        "REGIONAL",
        "BOTH",
        "NONE"
    ]

    results.append(
        create_result(
            "Valid holiday types",
            len(df),
            (
                ~df["holiday_type"].isin(valid_types)
            ).sum(),
            "Holiday type must be recognized."
        )
    )

    expected_holiday = (
        df["holiday_type"] != "NONE"
    ).astype(int)

    results.append(
        create_result(
            "Holiday type consistency",
            len(df),
            (
                df["is_holiday"]
                != expected_holiday
            ).sum(),
            "Holiday type must match holiday flag."
        )
    )

    expected_name_flag = (
        df["holiday_name"] != "NONE"
    ).astype(int)

    results.append(
        create_result(
            "Holiday name consistency",
            len(df),
            (
                df["is_holiday"]
                != expected_name_flag
            ).sum(),
            "Holiday name must match holiday flag."
        )
    )

    state_consistency = (
        df.groupby(["state", "date"])["is_holiday"]
        .nunique()
    )

    results.append(
        create_result(
            "Regional holiday consistency",
            len(state_consistency),
            (state_consistency > 1).sum(),
            "Cities within the same state share "
            "the configured regional calendar."
        )
    )

    return results


# ==========================================
# ANALYZE GENERATED CALENDAR
# ==========================================

def analyze_calendar(df):

    city_summary = (
        df.groupby(
            ["city", "state"]
        )
        .agg(
            total_days=("date", "size"),
            holiday_days=("is_holiday", "sum"),
            weekend_days=("is_weekend", "sum")
        )
        .reset_index()
    )

    holiday_type_summary = (
        df["holiday_type"]
        .value_counts()
        .to_dict()
    )

    annual_summary = (
        df.assign(
            year=pd.to_datetime(df["date"]).dt.year
        )
        .groupby("year")
        .agg(
            records=("date", "size"),
            holiday_records=("is_holiday", "sum"),
            weekend_records=("is_weekend", "sum")
        )
        .reset_index()
    )

    return {
        "total_records": len(df),

        "unique_cities": int(
            df["city_id"].nunique()
        ),

        "unique_states": int(
            df["state"].nunique()
        ),

        "unique_dates": int(
            df["date"].nunique()
        ),

        "total_holiday_records": int(
            df["is_holiday"].sum()
        ),

        "total_weekend_records": int(
            df["is_weekend"].sum()
        ),

        "holiday_type_distribution": {
            key: int(value)
            for key, value in holiday_type_summary.items()
        },

        "annual_summary": annual_summary.to_dict(
            orient="records"
        ),

        "city_summary": city_summary.to_dict(
            orient="records"
        )
    }


# ==========================================
# DISPLAY RESULTS
# ==========================================

def display_results(results, analysis):

    print("\n" + "=" * 85)
    print("FOODBRIDGE AI - HOLIDAY CALENDAR GENERATION")
    print("=" * 85)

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

    print("\nANNUAL CALENDAR SUMMARY")

    print(
        pd.DataFrame(
            analysis["annual_summary"]
        ).to_string(index=False)
    )

    print("\nCITY-WISE CALENDAR SUMMARY")

    print(
        pd.DataFrame(
            analysis["city_summary"]
        ).to_string(index=False)
    )

    print("\nHOLIDAY TYPE DISTRIBUTION")

    for key, value in (
        analysis["holiday_type_distribution"].items()
    ):

        print(f"{key}: {value}")

    passed = sum(
        result["status"] == "PASSED"
        for result in results
    )

    print("\n" + "=" * 85)
    print("Total records:", analysis["total_records"])
    print("Total checks:", len(results))
    print("Passed:", passed)
    print("Failed:", len(results) - passed)
    print("=" * 85)


# ==========================================
# SAVE CALENDAR AND REPORT
# ==========================================

def save_outputs(df, results, analysis):

    PROCESSED_DATA_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    REPORTS_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    passed = sum(
        result["status"] == "PASSED"
        for result in results
    )

    all_passed = passed == len(results)

    report = {
        "project": "FoodBridge AI",

        "module": "NGO Demand Prediction",

        "stage": "Holiday Calendar Generation",

        "generated_at": datetime.now(
            timezone.utc
        ).isoformat(),

        "calendar_source": "Python holidays library",

        "holidays_library_version": holidays.__version__,

        "country": HOLIDAY_COUNTRY_CODE,

        "years": HOLIDAY_YEARS,

        "total_checks": len(results),

        "passed_checks": passed,

        "failed_checks": len(results) - passed,

        "overall_status": (
            "PASSED" if all_passed else "FAILED"
        ),

        "checks": results,

        "analysis": analysis
    }

    with open(
        HOLIDAY_CALENDAR_REPORT_PATH,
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
        "Holiday report saved: %s",
        HOLIDAY_CALENDAR_REPORT_PATH
    )

    if all_passed:

        df.to_csv(
            HOLIDAY_CALENDAR_PATH,
            index=False
        )

        logger.info(
            "Holiday calendar saved: %s",
            HOLIDAY_CALENDAR_PATH
        )


# ==========================================
# MAIN EXECUTION
# ==========================================

def main():

    try:

        logger.info(
            "Starting holiday calendar generation"
        )

        city_df = load_city_master()

        national_calendar, regional_calendars = (
            load_holiday_calendars(city_df)
        )

        df = generate_calendar(
            city_df,
            national_calendar,
            regional_calendars
        )

        results = validate_calendar(
            df,
            city_df
        )

        analysis = analyze_calendar(df)

        display_results(
            results,
            analysis
        )

        save_outputs(
            df,
            results,
            analysis
        )

        if all(
            result["status"] == "PASSED"
            for result in results
        ):

            logger.info(
                "Holiday calendar generation completed."
            )

            return 0

        logger.error(
            "Holiday calendar validation failed."
        )

        return 1

    except Exception:

        logger.exception(
            "Holiday calendar generation failed."
        )

        return 1


if __name__ == "__main__":

    sys.exit(main())