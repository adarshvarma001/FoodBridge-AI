import json
import logging
import sys

from datetime import datetime, timezone

import numpy as np
import pandas as pd

from src.config import (
    DATASET_PATHS,
    GENERATED_DEMAND_PATH,
    MODEL_READY_DATASET_PATH,
    SIMULATION_PROFILE_PATH,
    HOLIDAY_CALENDAR_PATH,
    GENERATION_REPORT_PATH,
    REPORTS_DIR,

    FINAL_STRUCTURAL_REPORT_PATH,
    FINAL_STRUCTURAL_CHECKS_PATH,

    EXPECTED_FINAL_HISTORICAL_SHAPE,
    EXPECTED_FINAL_MODEL_READY_SHAPE,
    EXPECTED_FINAL_PROFILE_SHAPE,
    EXPECTED_FINAL_CALENDAR_SHAPE,

    EXPECTED_FINAL_HISTORICAL_MISSING_VALUES,
    EXPECTED_FINAL_MODEL_READY_MISSING_VALUES,

    EXPECTED_NGO_COUNT,
    EXPECTED_CITY_COUNT,
    EXPECTED_GENERATED_DAYS,
    EXPECTED_MODEL_READY_DAYS_PER_NGO,
    EXPECTED_WARMUP_RECORDS,

    GENERATION_START_DATE,
    GENERATION_END_DATE,
    EXPECTED_MODEL_READY_START_DATE,
    HISTORY_WARMUP_DAYS,

    GENERATED_DEMAND_COLUMNS,
    MODEL_FEATURES,
    MODEL_CATEGORICAL_FEATURES,
    MODEL_NUMERICAL_FEATURES,
    HISTORICAL_FEATURES,

    PROCUREMENT_PROBABILITY_RANGE,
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

KEY_COLUMNS = ["ngo_id", "date"]


# ==========================================
# LOAD FINAL DATASETS
# ==========================================

def load_final_datasets():

    paths = {
        "historical": GENERATED_DEMAND_PATH,
        "model_ready": MODEL_READY_DATASET_PATH,
        "profiles": SIMULATION_PROFILE_PATH,
        "calendar": HOLIDAY_CALENDAR_PATH,
        "ngo_master": DATASET_PATHS["ngo_master"],
        "city_master": DATASET_PATHS["city_master"]
    }

    datasets = {}

    for name, path in paths.items():

        if not path.is_file():

            raise FileNotFoundError(
                f"Required dataset missing: {path}"
            )

        datasets[name] = pd.read_csv(path)

        logger.info(
            "%s loaded: %s",
            name,
            datasets[name].shape
        )

    return datasets


# ==========================================
# VALIDATION RESULT HELPER
# ==========================================

def add_check(
    results,
    name,
    records_checked,
    error_count,
    description
):

    results.append(
        create_result(
            name,
            records_checked,
            error_count,
            description
        )
    )


# ==========================================
# FILE CHECKSUM VALIDATION
# ==========================================

def validate_file_integrity(results):

    with open(
        GENERATION_REPORT_PATH,
        "r",
        encoding="utf-8"
    ) as file:

        report = json.load(file)

    add_check(
        results,
        "Generation report status",
        1,
        int(report["overall_status"] != "PASSED"),
        "Dataset generation must have passed."
    )

    output_paths = [
        GENERATED_DEMAND_PATH,
        MODEL_READY_DATASET_PATH,
        SIMULATION_PROFILE_PATH
    ]

    for path in output_paths:

        expected_hash = report[
            "output_files"
        ][path.name]["sha256"]

        actual_hash = calculate_sha256(path)

        add_check(
            results,
            f"Checksum: {path.name}",
            1,
            int(expected_hash != actual_hash),
            "Saved dataset must match its recorded checksum."
        )

    source_paths = {
        **DATASET_PATHS,
        "holiday_calendar": HOLIDAY_CALENDAR_PATH
    }

    for name, path in source_paths.items():

        expected_hash = report[
            "source_checksums"
        ][name]

        actual_hash = calculate_sha256(path)

        add_check(
            results,
            f"Source preservation: {name}",
            1,
            int(expected_hash != actual_hash),
            "Original source must remain unchanged."
        )


# ==========================================
# DATASET DIMENSION VALIDATION
# ==========================================

def validate_dimensions(datasets, results):

    expected_shapes = {
        "historical":
            EXPECTED_FINAL_HISTORICAL_SHAPE,

        "model_ready":
            EXPECTED_FINAL_MODEL_READY_SHAPE,

        "profiles":
            EXPECTED_FINAL_PROFILE_SHAPE,

        "calendar":
            EXPECTED_FINAL_CALENDAR_SHAPE
    }

    for name, expected_shape in expected_shapes.items():

        df = datasets[name]

        add_check(
            results,
            f"Dataset dimensions: {name}",
            len(df),
            int(df.shape != expected_shape),
            f"Expected shape: {expected_shape}"
        )


# ==========================================
# SCHEMA VALIDATION
# ==========================================

def validate_schema(df, name, results):

    add_check(
        results,
        f"{name}: column schema",
        len(df.columns),
        int(
            list(df.columns)
            != GENERATED_DEMAND_COLUMNS
        ),
        "Dataset columns must match configuration."
    )

    add_check(
        results,
        f"{name}: required ML features",
        len(MODEL_FEATURES),
        len(
            set(MODEL_FEATURES)
            - set(df.columns)
        ),
        "All configured model features must exist."
    )

    add_check(
        results,
        f"{name}: target column",
        1,
        int(TARGET_COLUMN not in df.columns),
        "Target variable must exist."
    )

    for column in MODEL_CATEGORICAL_FEATURES:

        valid_type = (
            pd.api.types.is_string_dtype(
                df[column]
            )
        )

        add_check(
            results,
            f"{name}: categorical type {column}",
            len(df),
            int(not valid_type),
            "Categorical feature must contain strings."
        )

    for column in MODEL_NUMERICAL_FEATURES:

        valid_type = (
            pd.api.types.is_numeric_dtype(
                df[column]
            )
        )

        add_check(
            results,
            f"{name}: numerical type {column}",
            len(df),
            int(not valid_type),
            "Numerical feature must be numeric."
        )


# ==========================================
# PRIMARY KEY AND COVERAGE VALIDATION
# ==========================================

def validate_primary_keys(
    df,
    name,
    expected_days,
    results
):

    add_check(
        results,
        f"{name}: duplicate primary keys",
        len(df),
        df.duplicated(KEY_COLUMNS).sum(),
        "NGO-date combinations must be unique."
    )

    add_check(
        results,
        f"{name}: missing primary keys",
        len(df),
        df[KEY_COLUMNS].isna().sum().sum(),
        "Primary keys cannot be missing."
    )

    add_check(
        results,
        f"{name}: unique NGO count",
        df["ngo_id"].nunique(),
        abs(
            df["ngo_id"].nunique()
            - EXPECTED_NGO_COUNT
        ),
        "All 300 NGOs must be represented."
    )

    add_check(
        results,
        f"{name}: unique city count",
        df["city"].nunique(),
        abs(
            df["city"].nunique()
            - EXPECTED_CITY_COUNT
        ),
        "All 20 cities must be represented."
    )

    counts = df.groupby("ngo_id").size()

    add_check(
        results,
        f"{name}: records per NGO",
        len(counts),
        (counts != expected_days).sum(),
        "Every NGO must have complete daily coverage."
    )


# ==========================================
# DATE COVERAGE VALIDATION
# ==========================================

def validate_date_coverage(
    df,
    name,
    start_date,
    end_date,
    results
):

    dates = pd.to_datetime(
        df["date"],
        format="%Y-%m-%d",
        errors="coerce"
    )

    add_check(
        results,
        f"{name}: valid dates",
        len(df),
        dates.isna().sum(),
        "Every record must contain a valid date."
    )

    expected_dates = pd.date_range(
        start=start_date,
        end=end_date,
        freq="D"
    )

    expected_index = pd.MultiIndex.from_product(
        [
            sorted(df["ngo_id"].unique()),
            expected_dates
        ],
        names=KEY_COLUMNS
    )

    actual_index = pd.MultiIndex.from_arrays(
        [df["ngo_id"], dates],
        names=KEY_COLUMNS
    )

    missing_keys = expected_index.difference(
        actual_index
    )

    unexpected_keys = actual_index.difference(
        expected_index
    )

    add_check(
        results,
        f"{name}: missing NGO-date records",
        len(expected_index),
        len(missing_keys),
        "Every expected NGO-date must exist."
    )

    add_check(
        results,
        f"{name}: unexpected NGO-date records",
        len(actual_index),
        len(unexpected_keys),
        "Records must remain inside the expected date range."
    )


# ==========================================
# MISSING VALUE VALIDATION
# ==========================================

def validate_missing_values(
    historical,
    model_ready,
    results
):

    add_check(
        results,
        "Historical missing value count",
        len(historical),
        abs(
            historical.isna().sum().sum()
            - EXPECTED_FINAL_HISTORICAL_MISSING_VALUES
        ),
        "Exactly 900 historical null values are expected."
    )

    add_check(
        results,
        "Model-ready missing value count",
        len(model_ready),
        abs(
            model_ready.isna().sum().sum()
            - EXPECTED_FINAL_MODEL_READY_MISSING_VALUES
        ),
        "Training data must not contain missing values."
    )

    first_day = historical["date"].eq(
        GENERATION_START_DATE
    )

    for column in historical.columns:

        if column in HISTORICAL_FEATURES:

            expected_missing = first_day

        else:

            expected_missing = pd.Series(
                False,
                index=historical.index
            )

        actual_missing = historical[column].isna()

        mismatch_count = (
            actual_missing != expected_missing
        ).sum()

        add_check(
            results,
            f"Missing value placement: {column}",
            len(historical),
            mismatch_count,
            "Only first-day historical lags may be missing."
        )


# ==========================================
# NUMERICAL VALIDATION
# ==========================================

def validate_numeric_values(df, name, results):

    numeric_columns = df.select_dtypes(
        include=[np.number]
    ).columns

    infinite_count = int(
        np.isinf(
            df[numeric_columns].to_numpy()
        ).sum()
    )

    add_check(
        results,
        f"{name}: infinite numerical values",
        len(df),
        infinite_count,
        "Numerical values must not be infinite."
    )

    nonnegative_columns = [
        TARGET_COLUMN,
        "available_food_stock",
        "days_since_last_donation",
        *HISTORICAL_FEATURES
    ]

    for column in nonnegative_columns:

        add_check(
            results,
            f"{name}: nonnegative {column}",
            len(df),
            (df[column] < 0).sum(),
            "Values must be nonnegative."
        )

    positive_columns = [
        "daily_capacity_meals",
        "current_beneficiaries"
    ]

    for column in positive_columns:

        add_check(
            results,
            f"{name}: positive {column}",
            len(df),
            (df[column] <= 0).sum(),
            "Values must be greater than zero."
        )

    integer_columns = [
        TARGET_COLUMN,
        "daily_capacity_meals",
        "current_beneficiaries",
        "days_since_last_donation",
        "day_of_week",
        "month",
        "is_weekend",
        "is_holiday"
    ]

    for column in integer_columns:

        values = df[column]

        invalid = (
            values.isna()
            | ~np.isfinite(values)
            | (values % 1 != 0)
        )

        add_check(
            results,
            f"{name}: integer values {column}",
            len(df),
            invalid.sum(),
            "Column must contain whole-number values."
        )

    range_checks = {
        "day_of_week": (0, 6),
        "month": (1, 12),
        "is_weekend": (0, 1),
        "is_holiday": (0, 1)
    }

    for column, limits in range_checks.items():

        invalid = ~df[column].between(
            limits[0],
            limits[1]
        )

        add_check(
            results,
            f"{name}: valid range {column}",
            len(df),
            invalid.sum(),
            f"Allowed range: {limits}"
        )

    add_check(
        results,
        f"{name}: inventory capacity constraint",
        len(df),
        (
            df["available_food_stock"]
            > df["daily_capacity_meals"]
        ).sum(),
        "Inventory must respect the simulated stock limit."
    )


# ==========================================
# NGO MASTER RELATIONAL VALIDATION
# ==========================================

def validate_ngo_relationships(
    df,
    ngo_master,
    city_master,
    results
):

    add_check(
        results,
        "NGO master primary key uniqueness",
        len(ngo_master),
        ngo_master["ngo_id"].duplicated().sum(),
        "NGO identifiers must be unique."
    )

    add_check(
        results,
        "City master primary key uniqueness",
        len(city_master),
        city_master["city_id"].duplicated().sum(),
        "City identifiers must be unique."
    )

    add_check(
        results,
        "NGO master city foreign keys",
        len(ngo_master),
        (
            ~ngo_master["city_id"].isin(
                city_master["city_id"]
            )
        ).sum(),
        "NGO cities must exist in the city master."
    )

    add_check(
        results,
        "Historical NGO foreign keys",
        len(df),
        (
            ~df["ngo_id"].isin(
                ngo_master["ngo_id"]
            )
        ).sum(),
        "All generated NGOs must exist in master data."
    )

    attributes = [
        "city",
        "ngo_type",
        "beneficiary_group",
        "daily_capacity_meals"
    ]

    reference = ngo_master[
        ["ngo_id"] + attributes
    ]

    merged = df.merge(
        reference,
        on="ngo_id",
        how="left",
        suffixes=("", "_master"),
        validate="many_to_one"
    )

    for column in attributes:

        invalid = (
            merged[column + "_master"].isna()
            | (
                merged[column]
                != merged[column + "_master"]
            )
        )

        add_check(
            results,
            f"NGO master alignment: {column}",
            len(merged),
            invalid.sum(),
            "Static NGO attributes must match master data."
        )


# ==========================================
# CALENDAR RELATIONAL VALIDATION
# ==========================================

def validate_calendar_relationships(
    df,
    calendar,
    results
):

    calendar_features = [
        "day_of_week",
        "month",
        "is_weekend",
        "is_holiday"
    ]

    add_check(
        results,
        "Calendar primary key uniqueness",
        len(calendar),
        calendar.duplicated(
            ["city", "date"]
        ).sum(),
        "City-date calendar keys must be unique."
    )

    reference = calendar[
        ["city", "date"] + calendar_features
    ]

    merged = df.merge(
        reference,
        on=["city", "date"],
        how="left",
        suffixes=("", "_calendar"),
        validate="many_to_one"
    )

    for column in calendar_features:

        invalid = (
            merged[column + "_calendar"].isna()
            | (
                merged[column]
                != merged[column + "_calendar"]
            )
        )

        add_check(
            results,
            f"Calendar alignment: {column}",
            len(merged),
            invalid.sum(),
            "Calendar features must match reference data."
        )

    dates = pd.to_datetime(
        df["date"],
        format="%Y-%m-%d",
        errors="raise"
    )

    derived_features = {
        "day_of_week": dates.dt.dayofweek,
        "month": dates.dt.month,
        "is_weekend": (
            dates.dt.dayofweek.isin([5, 6])
            .astype(int)
        )
    }

    for column, expected in derived_features.items():

        add_check(
            results,
            f"Independent calendar calculation: {column}",
            len(df),
            (df[column] != expected).sum(),
            "Calendar feature must agree with actual date."
        )

    holiday_consistency = df.groupby(
        ["city", "date"]
    )["is_holiday"].nunique()

    add_check(
        results,
        "City-date holiday consistency",
        len(holiday_consistency),
        (holiday_consistency != 1).sum(),
        "All NGOs in a city must share the holiday flag."
    )


# ==========================================
# SIMULATION PROFILE VALIDATION
# ==========================================

def validate_simulation_profiles(
    profiles,
    ngo_master,
    results
):

    add_check(
        results,
        "Simulation profile duplicate NGO IDs",
        len(profiles),
        profiles["ngo_id"].duplicated().sum(),
        "Each NGO must have exactly one profile."
    )

    add_check(
        results,
        "Simulation profile missing values",
        len(profiles),
        profiles.isna().sum().sum(),
        "Simulation profiles must be complete."
    )

    expected_ids = set(
        ngo_master["ngo_id"]
    )

    actual_ids = set(
        profiles["ngo_id"]
    )

    add_check(
        results,
        "Simulation profile NGO coverage",
        len(profiles),
        len(expected_ids.symmetric_difference(actual_ids)),
        "Profiles must cover exactly the master NGO IDs."
    )

    lower, upper = PROCUREMENT_PROBABILITY_RANGE

    add_check(
        results,
        "Simulation procurement probability range",
        len(profiles),
        (
            ~profiles["procurement_probability"]
            .between(lower, upper)
        ).sum(),
        "Procurement probabilities must respect configuration."
    )

    numeric_columns = profiles.select_dtypes(
        include=[np.number]
    ).columns

    add_check(
        results,
        "Simulation profile finite values",
        len(profiles),
        (
            ~np.isfinite(
                profiles[numeric_columns].to_numpy()
            )
        ).sum(),
        "Simulation parameters must be finite."
    )


# ==========================================
# MODEL-READY WARM-UP VALIDATION
# ==========================================

def validate_warmup_removal(
    historical,
    model_ready,
    results
):

    removed_records = (
        len(historical) - len(model_ready)
    )

    add_check(
        results,
        "Expected warm-up records removed",
        len(historical),
        abs(
            removed_records
            - EXPECTED_WARMUP_RECORDS
        ),
        "Exactly 9000 warm-up records must be removed."
    )

    sorted_history = historical.sort_values(
        KEY_COLUMNS
    ).reset_index(drop=True)

    history_days = sorted_history.groupby(
        "ngo_id"
    ).cumcount()

    expected_ready = sorted_history.loc[
        history_days >= HISTORY_WARMUP_DAYS
    ].reset_index(drop=True)

    actual_ready = model_ready.sort_values(
        KEY_COLUMNS
    ).reset_index(drop=True)

    identical = expected_ready.equals(
        actual_ready
    )

    add_check(
        results,
        "Exact model-ready dataset reconstruction",
        len(actual_ready),
        int(not identical),
        "Model-ready dataset must exactly match history after warm-up."
    )

    add_check(
        results,
        "Model-ready start date",
        len(model_ready),
        int(
            model_ready["date"].min()
            != EXPECTED_MODEL_READY_START_DATE
        ),
        "Model-ready records must start on 2023-01-31."
    )


# ==========================================
# SAVE VALIDATION REPORTS
# ==========================================

def save_reports(results, datasets):

    REPORTS_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    passed = sum(
        result["status"] == "PASSED"
        for result in results
    )

    failed = len(results) - passed

    report = {
        "project": "FoodBridge AI",

        "module": "NGO Demand Prediction",

        "stage": "Final Structural Validation",

        "validated_at": datetime.now(
            timezone.utc
        ).isoformat(),

        "dataset_type": "SYNTHETIC",

        "dataset_shapes": {
            name: list(df.shape)
            for name, df in datasets.items()
        },

        "total_checks": len(results),

        "passed_checks": passed,

        "failed_checks": failed,

        "overall_status": (
            "PASSED"
            if failed == 0
            else "FAILED"
        ),

        "checks": results
    }

    pd.DataFrame(results).to_csv(
        FINAL_STRUCTURAL_CHECKS_PATH,
        index=False
    )

    with open(
        FINAL_STRUCTURAL_REPORT_PATH,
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
        "Structural report saved: %s",
        FINAL_STRUCTURAL_REPORT_PATH
    )

    logger.info(
        "Structural checks saved: %s",
        FINAL_STRUCTURAL_CHECKS_PATH
    )


# ==========================================
# MAIN EXECUTION
# ==========================================

def main():

    try:

        logger.info(
            "Starting final structural validation"
        )

        datasets = load_final_datasets()

        historical = datasets["historical"]

        model_ready = datasets["model_ready"]

        profiles = datasets["profiles"]

        calendar = datasets["calendar"]

        ngo_master = datasets["ngo_master"]

        city_master = datasets["city_master"]

        results = []

        validate_file_integrity(results)

        validate_dimensions(
            datasets,
            results
        )

        for name, df in [
            ("historical", historical),
            ("model_ready", model_ready)
        ]:

            validate_schema(
                df,
                name,
                results
            )

            expected_days = (
                EXPECTED_GENERATED_DAYS
                if name == "historical"
                else EXPECTED_MODEL_READY_DAYS_PER_NGO
            )

            validate_primary_keys(
                df,
                name,
                expected_days,
                results
            )

            start_date = (
                GENERATION_START_DATE
                if name == "historical"
                else EXPECTED_MODEL_READY_START_DATE
            )

            validate_date_coverage(
                df,
                name,
                start_date,
                GENERATION_END_DATE,
                results
            )

            validate_numeric_values(
                df,
                name,
                results
            )

        validate_missing_values(
            historical,
            model_ready,
            results
        )

        validate_ngo_relationships(
            historical,
            ngo_master,
            city_master,
            results
        )

        validate_calendar_relationships(
            historical,
            calendar,
            results
        )

        validate_simulation_profiles(
            profiles,
            ngo_master,
            results
        )

        validate_warmup_removal(
            historical,
            model_ready,
            results
        )

        print("\n" + "=" * 95)

        print(
            "FOODBRIDGE AI - FINAL STRUCTURAL VALIDATION"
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
            datasets
        )

        return 0 if failed == 0 else 1

    except Exception:

        logger.exception(
            "Final structural validation failed."
        )

        return 1


if __name__ == "__main__":

    sys.exit(main())