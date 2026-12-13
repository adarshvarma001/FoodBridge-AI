import hashlib
import json
import logging
import sys

from collections import deque
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from src.config import (
    DATASET_PATHS,
    PROCESSED_DATA_DIR,
    REPORTS_DIR,
    HOLIDAY_CALENDAR_PATH,
    HOLIDAY_CALENDAR_REPORT_PATH,
    GENERATED_DEMAND_PATH,
    MODEL_READY_DATASET_PATH,
    GENERATION_REPORT_PATH,
    SIMULATION_PROFILE_PATH,
    GENERATION_START_DATE,
    GENERATION_END_DATE,
    GENERATION_RANDOM_STATE,
    GENERATION_PARAMETERS,
    HISTORY_WARMUP_DAYS,
    EXPECTED_NGO_COUNT,
    EXPECTED_GENERATED_DAYS,
    EXPECTED_GENERATED_RECORDS,
    EXPECTED_MODEL_READY_RECORDS,
    GENERATED_DEMAND_COLUMNS,
    BENEFICIARY_VARIATION_STD,
    INITIAL_STOCK_RATIO_RANGE,
    DONATION_ARRIVAL_PROBABILITY_RANGE,
    DONATION_QUANTITY_RATIO_RANGE,
    STOCK_RETENTION_FACTOR,
    TARGET_COLUMN,
    TRAIN_END_DATE,
    VALIDATION_START_DATE,
    VALIDATION_END_DATE,
    TEST_START_DATE,
    TEST_END_DATE,
    PROCUREMENT_PROBABILITY_RANGE,
    PROCUREMENT_QUANTITY_RATIO_RANGE,
    INVENTORY_RANDOM_STATE
)

from src.validate_relationships import create_result


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S"
)

logger = logging.getLogger(__name__)


# ==========================================
# FILE CHECKSUM
# ==========================================

def calculate_sha256(path):

    digest = hashlib.sha256()

    with open(path, "rb") as file:

        for chunk in iter(
            lambda: file.read(65536),
            b""
        ):

            digest.update(chunk)

    return digest.hexdigest()


# ==========================================
# LOAD SOURCE DATASETS
# ==========================================

def load_source_data():

    with open(
        HOLIDAY_CALENDAR_REPORT_PATH,
        "r",
        encoding="utf-8"
    ) as file:

        calendar_report = json.load(file)

    if calendar_report["overall_status"] != "PASSED":

        raise ValueError(
            "Holiday calendar validation has not passed."
        )

    city_df = pd.read_csv(
        DATASET_PATHS["city_master"]
    )

    ngo_df = pd.read_csv(
        DATASET_PATHS["ngo_master"]
    )

    calendar_df = pd.read_csv(
        HOLIDAY_CALENDAR_PATH
    )

    calendar_df["date"] = pd.to_datetime(
        calendar_df["date"],
        format="%Y-%m-%d",
        errors="raise"
    )

    if len(ngo_df) != EXPECTED_NGO_COUNT:

        raise ValueError(
            "Unexpected NGO count."
        )

    if ngo_df["ngo_id"].duplicated().any():

        raise ValueError(
            "Duplicate NGO identifiers."
        )

    if calendar_df.duplicated(
        ["city_id", "date"]
    ).any():

        raise ValueError(
            "Duplicate calendar primary keys."
        )

    if not ngo_df["city_id"].isin(
        city_df["city_id"]
    ).all():

        raise ValueError(
            "Invalid NGO city references."
        )

    if (
        ngo_df["daily_capacity_meals"] <= 0
    ).any():

        raise ValueError(
            "Invalid NGO capacity."
        )

    if (
        ngo_df["current_beneficiaries"] <= 0
    ).any():

        raise ValueError(
            "Invalid beneficiary population."
        )

    logger.info(
        "City master loaded: %s",
        city_df.shape
    )

    logger.info(
        "NGO master loaded: %s",
        ngo_df.shape
    )

    logger.info(
        "Holiday calendar loaded: %s",
        calendar_df.shape
    )

    return (
        city_df,
        ngo_df,
        calendar_df
    )


# ==========================================
# CREATE NGO SIMULATION PROFILES
# ==========================================

def create_simulation_profiles(ngo_df, rng):

    inventory_rng = np.random.default_rng(
        INVENTORY_RANDOM_STATE
    )

    profiles = []

    for ngo in ngo_df.sort_values(
        "ngo_id"
    ).itertuples(index=False):

        profile = {
            "ngo_id": ngo.ngo_id,

            "annual_growth": rng.uniform(
                *GENERATION_PARAMETERS[
                    "annual_growth_range"
                ]
            ),

            "meals_per_beneficiary": rng.uniform(
                *GENERATION_PARAMETERS[
                    "meals_per_beneficiary_range"
                ]
            ),

            "seasonal_amplitude": rng.uniform(
                *GENERATION_PARAMETERS[
                    "seasonal_amplitude_range"
                ]
            ),

            "seasonal_phase": rng.uniform(
                0,
                2 * np.pi
            ),

            "weekend_multiplier": rng.uniform(
                *GENERATION_PARAMETERS[
                    "weekend_multiplier_range"
                ]
            ),

            "holiday_multiplier": rng.uniform(
                *GENERATION_PARAMETERS[
                    "holiday_multiplier_range"
                ]
            ),

            "historical_persistence": rng.uniform(
                *GENERATION_PARAMETERS[
                    "historical_persistence_range"
                ]
            ),

            "random_noise_std": rng.uniform(
                *GENERATION_PARAMETERS[
                    "random_noise_std_range"
                ]
            ),

            "donation_arrival_probability": rng.uniform(
                *DONATION_ARRIVAL_PROBABILITY_RANGE
            ),

            "procurement_probability": inventory_rng.uniform(
                *PROCUREMENT_PROBABILITY_RANGE
            )
        }

        profiles.append(profile)

    return pd.DataFrame(profiles)


# ==========================================
# GENERATE BENEFICIARY POPULATION
# ==========================================

def generate_beneficiaries(
    base_population,
    annual_growth,
    elapsed_days,
    rng
):

    growth_multiplier = (
        1 + annual_growth
    ) ** (
        elapsed_days / 365.25
    )

    population_noise = rng.normal(
        0,
        BENEFICIARY_VARIATION_STD
    )

    population = (
        base_population
        * growth_multiplier
        * (1 + population_noise)
    )

    return max(
        1,
        int(round(population))
    )


# ==========================================
# GENERATE UNDERLYING DEMAND
# ==========================================

def generate_daily_demand(
    beneficiaries,
    profile,
    calendar,
    previous_demand,
    rng
):

    base_demand = (
        beneficiaries
        * profile.meals_per_beneficiary
    )

    day_of_year = (
        calendar.date.dayofyear
    )

    days_in_year = (
        366
        if calendar.date.is_leap_year
        else 365
    )

    seasonal_multiplier = (
        1
        + profile.seasonal_amplitude
        * np.sin(
            2 * np.pi
            * day_of_year / days_in_year
            + profile.seasonal_phase
        )
    )

    weekend_multiplier = (
        profile.weekend_multiplier
        if calendar.is_weekend
        else 1.0
    )

    holiday_multiplier = (
        profile.holiday_multiplier
        if calendar.is_holiday
        else 1.0
    )

    event_multiplier = 1.0

    if rng.random() < GENERATION_PARAMETERS[
        "unexpected_event_probability"
    ]:

        event_multiplier = rng.uniform(
            *GENERATION_PARAMETERS[
                "unexpected_event_multiplier_range"
            ]
        )

    underlying_demand = (
        base_demand
        * seasonal_multiplier
        * weekend_multiplier
        * holiday_multiplier
        * event_multiplier
    )

    persistence = (
        profile.historical_persistence
    )

    if previous_demand is None:

        persistent_demand = underlying_demand

    else:

        persistent_demand = (
            persistence * previous_demand
            + (1 - persistence)
            * underlying_demand
        )

    noise = rng.normal(
        0,
        profile.random_noise_std
        * underlying_demand
    )

    demand = max(
        0,
        int(round(
            persistent_demand + noise
        ))
    )

    return demand


# ==========================================
# GENERATE ONE NGO HISTORY
# ==========================================

def generate_ngo_history(
    ngo,
    profile,
    calendar_df,
    rng
):

    records = []

    ngo_number = int(
        ngo.ngo_id.split("_")[-1]
    )

    inventory_rng = np.random.default_rng(
        np.random.SeedSequence([
            INVENTORY_RANDOM_STATE,
            ngo_number
        ])
    )

    history = deque(
        maxlen=30
    )

    capacity = int(
        ngo.daily_capacity_meals
    )

    base_population = int(
        ngo.current_beneficiaries
    )

    # Initial inventory is a simulation assumption.

    stock = (
        capacity
        * rng.uniform(
            *INITIAL_STOCK_RATIO_RANGE
        )
    )

    days_since_donation = int(
        rng.integers(0, 8)
    )

    previous_demand = None

    calendar_df = calendar_df.sort_values(
        "date"
    )

    if len(calendar_df) != EXPECTED_GENERATED_DAYS:

        raise ValueError(
            f"Incomplete calendar for {ngo.ngo_id}"
        )

    for elapsed_days, calendar in enumerate(
        calendar_df.itertuples(index=False)
    ):

        # ----------------------------------
        # Information known before forecast
        # ----------------------------------

        beneficiaries = generate_beneficiaries(
            base_population,
            profile.annual_growth,
            elapsed_days,
            rng
        )

        historical_values = list(history)

        previous_day = (
            historical_values[-1]
            if historical_values
            else np.nan
        )

        previous_week = (
            np.mean(
                historical_values[-7:]
            )
            if historical_values
            else np.nan
        )

        previous_month = (
            np.mean(historical_values)
            if historical_values
            else np.nan
        )

        # ----------------------------------
        # Scheduled food procurement
        # ----------------------------------

        procurement_quantity = 0.0

        if (
            inventory_rng.random()
            < profile.procurement_probability
        ):

            procurement_quantity = (
                capacity
                * inventory_rng.uniform(
                    *PROCUREMENT_QUANTITY_RATIO_RANGE
                )
            )

        # Procurement occurs before the
        # forecast-time inventory snapshot.

        stock = min(
            float(capacity),
            stock + procurement_quantity
        )

        opening_stock = round(
            stock,
            2
        )

        opening_donation_age = (
            days_since_donation
        )

        # ----------------------------------
        # Simulate unknown future demand
        # ----------------------------------

        demand = generate_daily_demand(
            beneficiaries,
            profile,
            calendar,
            previous_demand,
            rng
        )

        records.append({
            "ngo_id": ngo.ngo_id,

            "date": calendar.date.strftime(
                "%Y-%m-%d"
            ),

            "city": ngo.city,

            "ngo_type": ngo.ngo_type,

            "beneficiary_group":
                ngo.beneficiary_group,

            "daily_capacity_meals": capacity,

            "current_beneficiaries":
                beneficiaries,

            "previous_day_demand":
                previous_day,

            "previous_week_avg_demand":
                round(previous_week, 2),

            "previous_month_avg_demand":
                round(previous_month, 2),

            "available_food_stock":
                opening_stock,

            "days_since_last_donation":
                opening_donation_age,

            "day_of_week":
                int(calendar.day_of_week),

            "month":
                int(calendar.month),

            "is_weekend":
                int(calendar.is_weekend),

            "is_holiday":
                int(calendar.is_holiday),

            "expected_meal_demand":
                demand
        })

        # ----------------------------------
        # End-of-day operational simulation
        # ----------------------------------

        donation_arrived = (
            rng.random()
            < profile.donation_arrival_probability
        )

        donation_quantity = 0.0

        if donation_arrived:

            donation_quantity = (
                capacity
                * rng.uniform(
                    *DONATION_QUANTITY_RATIO_RANGE
                )
            )

            days_since_donation = 0

        else:

            days_since_donation += 1

        available_inventory = min(
            capacity,
            stock + donation_quantity
        )

        meals_served = min(
            demand,
            capacity,
            available_inventory
        )

        stock = max(
            0.0,
            (
                available_inventory
                - meals_served
            ) * STOCK_RETENTION_FACTOR
        )

        # Today's demand becomes available
        # only for subsequent forecasts.

        history.append(demand)

        previous_demand = demand

    return records


# ==========================================
# GENERATE COMPLETE DATASET
# ==========================================

def generate_dataset(
    ngo_df,
    calendar_df,
    profiles_df,
    rng
):

    all_records = []

    profile_lookup = {
        profile.ngo_id: profile

        for profile in profiles_df.itertuples(
            index=False
        )
    }

    calendar_lookup = {
        city_id: group.copy()

        for city_id, group in calendar_df.groupby(
            "city_id"
        )
    }

    sorted_ngos = ngo_df.sort_values(
        "ngo_id"
    )

    for index, ngo in enumerate(
        sorted_ngos.itertuples(index=False),
        start=1
    ):

        profile = profile_lookup[
            ngo.ngo_id
        ]

        city_calendar = calendar_lookup[
            ngo.city_id
        ]

        records = generate_ngo_history(
            ngo,
            profile,
            city_calendar,
            rng
        )

        all_records.extend(records)

        if index % 25 == 0:

            logger.info(
                "Generated %s/%s NGO histories",
                index,
                len(sorted_ngos)
            )

    df = pd.DataFrame(
        all_records,
        columns=GENERATED_DEMAND_COLUMNS
    )

    df = df.sort_values(
        ["ngo_id", "date"]
    ).reset_index(drop=True)

    return df


# ==========================================
# REMOVE WARM-UP PERIOD
# ==========================================

def create_model_ready_dataset(df):

    history_days = (
        df.groupby("ngo_id")
        .cumcount()
    )

    model_ready = df.loc[
        history_days >= HISTORY_WARMUP_DAYS
    ].copy()

    return model_ready.reset_index(
        drop=True
    )


# ==========================================
# VALIDATE GENERATED DATASET
# ==========================================

def validate_generated_dataset(
    df,
    model_ready,
    ngo_df,
    calendar_df
):

    results = []

    results.append(
        create_result(
            "Expected generated records",
            len(df),
            abs(
                len(df)
                - EXPECTED_GENERATED_RECORDS
            ),
            "Complete three-year NGO history."
        )
    )

    results.append(
        create_result(
            "Expected model-ready records",
            len(model_ready),
            abs(
                len(model_ready)
                - EXPECTED_MODEL_READY_RECORDS
            ),
            "Records after historical warm-up."
        )
    )

    results.append(
        create_result(
            "Generated dataset schema",
            len(df.columns),
            int(
                list(df.columns)
                != GENERATED_DEMAND_COLUMNS
            ),
            "Generated schema must match configuration."
        )
    )

    results.append(
        create_result(
            "Duplicate primary keys",
            len(df),
            df.duplicated(
                ["ngo_id", "date"]
            ).sum(),
            "NGO-date combinations must be unique."
        )
    )

    results.append(
        create_result(
            "Model-ready missing values",
            len(model_ready),
            model_ready.isna().sum().sum(),
            "Model-ready data must not contain nulls."
        )
    )

    results.append(
        create_result(
            "Valid NGO foreign keys",
            len(df),
            (
                ~df["ngo_id"].isin(
                    ngo_df["ngo_id"]
                )
            ).sum(),
            "All NGOs must exist in master data."
        )
    )

    ngo_counts = (
        df.groupby("ngo_id")
        .size()
        .reindex(
            ngo_df["ngo_id"],
            fill_value=0
        )
    )

    results.append(
        create_result(
            "Complete NGO histories",
            len(ngo_counts),
            (
                ngo_counts
                != EXPECTED_GENERATED_DAYS
            ).sum(),
            "Every NGO must have 1096 daily records."
        )
    )

    results.append(
        create_result(
            "Nonnegative demand",
            len(df),
            (
                df[TARGET_COLUMN] < 0
            ).sum(),
            "Demand must not be negative."
        )
    )

    results.append(
        create_result(
            "Positive beneficiary count",
            len(df),
            (
                df["current_beneficiaries"] <= 0
            ).sum(),
            "Beneficiary population must be positive."
        )
    )

    results.append(
        create_result(
            "Positive daily capacity",
            len(df),
            (
                df["daily_capacity_meals"] <= 0
            ).sum(),
            "Daily capacity must be positive."
        )
    )

    results.append(
        create_result(
            "Nonnegative food stock",
            len(df),
            (
                df["available_food_stock"] < 0
            ).sum(),
            "Food stock cannot be negative."
        )
    )

    results.append(
        create_result(
            "Stock within simulated capacity",
            len(df),
            (
                df["available_food_stock"]
                > df["daily_capacity_meals"]
            ).sum(),
            "Inventory follows simulated stock limit."
        )
    )

    results.append(
        create_result(
            "Nonnegative donation history",
            len(df),
            (
                df["days_since_last_donation"] < 0
            ).sum(),
            "Donation age cannot be negative."
        )
    )

    holiday_consistency = (
        df.groupby(
            ["city", "date"]
        )["is_holiday"]
        .nunique()
    )

    results.append(
        create_result(
            "City-date holiday consistency",
            len(holiday_consistency),
            (
                holiday_consistency > 1
            ).sum(),
            "NGOs in the same city share holiday flags."
        )
    )

    # Validate against the original calendar source.

    calendar_reference = calendar_df[
        [
            "city",
            "date",
            "day_of_week",
            "month",
            "is_weekend",
            "is_holiday"
        ]
    ].copy()

    calendar_reference["date"] = (
        calendar_reference["date"]
        .dt.strftime("%Y-%m-%d")
    )

    merged = df.merge(
        calendar_reference,
        on=["city", "date"],
        how="left",
        suffixes=("", "_calendar"),
        validate="many_to_one"
    )

    for feature in [
        "day_of_week",
        "month",
        "is_weekend",
        "is_holiday"
    ]:

        invalid = (
            merged[feature + "_calendar"].isna()
            | (
                merged[feature]
                != merged[feature + "_calendar"]
            )
        )

        results.append(
            create_result(
                f"{feature} calendar alignment",
                len(merged),
                invalid.sum(),
                "Generated feature must match calendar."
            )
        )

    return results


# ==========================================
# ANALYZE DATASET
# ==========================================

def analyze_dataset(df, model_ready):

    target = df[TARGET_COLUMN]

    capacity = df["daily_capacity_meals"]

    beneficiaries = df["current_beneficiaries"]

    dates = pd.to_datetime(
        model_ready["date"]
    )

    train_mask = (
        dates <= pd.Timestamp(
            TRAIN_END_DATE
        )
    )

    validation_mask = dates.between(
        pd.Timestamp(
            VALIDATION_START_DATE
        ),
        pd.Timestamp(
            VALIDATION_END_DATE
        )
    )

    test_mask = dates.between(
        pd.Timestamp(
            TEST_START_DATE
        ),
        pd.Timestamp(
            TEST_END_DATE
        )
    )

    return {
        "generated_records": len(df),

        "model_ready_records": len(model_ready),

        "warmup_records_removed": (
            len(df) - len(model_ready)
        ),

        "unique_ngos": int(
            df["ngo_id"].nunique()
        ),

        "unique_cities": int(
            df["city"].nunique()
        ),

        "start_date": str(
            df["date"].min()
        ),

        "end_date": str(
            df["date"].max()
        ),

        "minimum_demand": int(
            target.min()
        ),

        "maximum_demand": int(
            target.max()
        ),

        "mean_demand": round(
            float(target.mean()),
            4
        ),

        "median_demand": round(
            float(target.median()),
            4
        ),

        "demand_standard_deviation": round(
            float(target.std()),
            4
        ),

        "total_meal_demand": int(
            target.sum()
        ),

        "zero_demand_records": int(
            (target == 0).sum()
        ),

        "records_exceeding_capacity": int(
            (target > capacity).sum()
        ),

        "percentage_exceeding_capacity": round(
            float(
                (target > capacity).mean()
                * 100
            ),
            4
        ),

        "average_meals_per_beneficiary": round(
            float(
                (target / beneficiaries).mean()
            ),
            4
        ),

        "average_food_stock": round(
            float(
                df["available_food_stock"].mean()
            ),
            4
        ),

        "zero_stock_records": int(
            (
                df["available_food_stock"] == 0
            ).sum()
        ),

        "holiday_records": int(
            df["is_holiday"].sum()
        ),

        "weekend_records": int(
            df["is_weekend"].sum()
        ),

        "chronological_split": {
            "training_records": int(
                train_mask.sum()
            ),

            "validation_records": int(
                validation_mask.sum()
            ),

            "testing_records": int(
                test_mask.sum()
            )
        }
    }


# ==========================================
# DISPLAY GENERATION RESULTS
# ==========================================

def display_results(results, analysis):

    print("\n" + "=" * 85)

    print(
        "FOODBRIDGE AI - SYNTHETIC DEMAND GENERATION"
    )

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

    print("\nDATASET GENERATION SUMMARY")

    print(
        json.dumps(
            analysis,
            indent=4
        )
    )

    passed = sum(
        result["status"] == "PASSED"
        for result in results
    )

    print("\n" + "=" * 85)

    print("Total checks:", len(results))

    print("Passed:", passed)

    print("Failed:", len(results) - passed)

    print("=" * 85)


# ==========================================
# SAVE DATASETS AND REPORT
# ==========================================

def save_outputs(
    df,
    model_ready,
    profiles_df,
    results,
    analysis,
    source_checksums
):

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

    all_passed = (
        passed == len(results)
    )

    report = {
        "project": "FoodBridge AI",

        "module": "NGO Demand Prediction",

        "stage": "Synthetic Dataset Generation",

        "dataset_type": "SYNTHETIC",

        "generated_at": datetime.now(
            timezone.utc
        ).isoformat(),

        "random_state":
            GENERATION_RANDOM_STATE,

        "generation_parameters":
            GENERATION_PARAMETERS,

        "source_checksums":
            source_checksums,

        "total_checks": len(results),

        "passed_checks": passed,

        "failed_checks": len(results) - passed,

        "overall_status": (
            "PASSED"
            if all_passed
            else "FAILED"
        ),

        "checks": results,

        "analysis": analysis,

        "output_files": {}
    }

    if all_passed:

        outputs = {
            GENERATED_DEMAND_PATH: df,

            MODEL_READY_DATASET_PATH:
                model_ready,

            SIMULATION_PROFILE_PATH:
                profiles_df
        }

        for path, dataset in outputs.items():

            dataset.to_csv(
                path,
                index=False
            )

            report["output_files"][
                path.name
            ] = {
                "rows": len(dataset),

                "columns": len(
                    dataset.columns
                ),

                "sha256":
                    calculate_sha256(path),

                "size_bytes":
                    path.stat().st_size
            }

            logger.info(
                "Dataset saved: %s",
                path
            )

    with open(
        GENERATION_REPORT_PATH,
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
        "Generation report saved: %s",
        GENERATION_REPORT_PATH
    )


# ==========================================
# MAIN EXECUTION
# ==========================================

def main():

    try:

        logger.info(
            "Starting synthetic demand generation"
        )

        source_paths = {
            **DATASET_PATHS,

            "holiday_calendar":
                HOLIDAY_CALENDAR_PATH
        }

        source_checksums = {
            name: calculate_sha256(path)

            for name, path in source_paths.items()
        }

        rng = np.random.default_rng(
            GENERATION_RANDOM_STATE
        )

        (
            city_df,
            ngo_df,
            calendar_df
        ) = load_source_data()

        profiles_df = (
            create_simulation_profiles(
                ngo_df,
                rng
            )
        )

        logger.info(
            "Simulation profiles created: %s",
            len(profiles_df)
        )

        df = generate_dataset(
            ngo_df,
            calendar_df,
            profiles_df,
            rng
        )

        model_ready = (
            create_model_ready_dataset(df)
        )

        results = validate_generated_dataset(
            df,
            model_ready,
            ngo_df,
            calendar_df
        )

        current_checksums = {
            name: calculate_sha256(path)

            for name, path in source_paths.items()
        }

        changed_sources = sum(
            source_checksums[name]
            != current_checksums[name]

            for name in source_checksums
        )

        results.append(
            create_result(
                "Original source preservation",
                len(source_checksums),
                changed_sources,
                "Source datasets must remain unchanged."
            )
        )

        analysis = analyze_dataset(
            df,
            model_ready
        )

        display_results(
            results,
            analysis
        )

        save_outputs(
            df,
            model_ready,
            profiles_df,
            results,
            analysis,
            source_checksums
        )

        if all(
            result["status"] == "PASSED"
            for result in results
        ):

            logger.info(
                "Synthetic dataset generation completed."
            )

            return 0

        logger.error(
            "Generated dataset validation failed."
        )

        return 1

    except Exception:

        logger.exception(
            "Synthetic dataset generation failed."
        )

        return 1


if __name__ == "__main__":

    sys.exit(main())