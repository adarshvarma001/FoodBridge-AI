import json
import logging
import sys

from datetime import datetime, timezone

import numpy as np
import pandas as pd

from src.config import (
    INITIAL_DATASET_BACKUP_DIR,
    GENERATED_DEMAND_PATH,
    MODEL_READY_DATASET_PATH,
    SIMULATION_PROFILE_PATH,
    GENERATION_REPORT_PATH,
    INVENTORY_COMPARISON_REPORT_PATH,
    INVENTORY_COMPARISON_CSV_PATH,
    EXPECTED_GENERATED_RECORDS,
    EXPECTED_MODEL_READY_RECORDS,
    TARGET_COLUMN,
    MODEL_FEATURES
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
# LOAD DATASETS
# ==========================================

def load_datasets():

    old_df = pd.read_csv(
        INITIAL_DATASET_BACKUP_DIR
        / GENERATED_DEMAND_PATH.name
    )

    new_df = pd.read_csv(
        GENERATED_DEMAND_PATH
    )

    old_ready = pd.read_csv(
        INITIAL_DATASET_BACKUP_DIR
        / MODEL_READY_DATASET_PATH.name
    )

    new_ready = pd.read_csv(
        MODEL_READY_DATASET_PATH
    )

    old_profiles = pd.read_csv(
        INITIAL_DATASET_BACKUP_DIR
        / SIMULATION_PROFILE_PATH.name
    )

    new_profiles = pd.read_csv(
        SIMULATION_PROFILE_PATH
    )

    return (
        old_df,
        new_df,
        old_ready,
        new_ready,
        old_profiles,
        new_profiles
    )


# ==========================================
# INVENTORY STATISTICS
# ==========================================

def calculate_inventory_statistics(df):

    stock = df["available_food_stock"]

    demand = df[TARGET_COLUMN]

    capacity = df["daily_capacity_meals"]

    return {
        "records": int(len(df)),

        "minimum_stock": float(
            stock.min()
        ),

        "maximum_stock": float(
            stock.max()
        ),

        "average_stock": float(
            stock.mean()
        ),

        "median_stock": float(
            stock.median()
        ),

        "standard_deviation": float(
            stock.std()
        ),

        "first_quartile": float(
            stock.quantile(0.25)
        ),

        "third_quartile": float(
            stock.quantile(0.75)
        ),

        "zero_stock_records": int(
            (stock == 0).sum()
        ),

        "positive_stock_records": int(
            (stock > 0).sum()
        ),

        "zero_stock_percentage": float(
            (stock == 0).mean() * 100
        ),

        "negative_stock_records": int(
            (stock < 0).sum()
        ),

        "stock_exceeding_capacity": int(
            (stock > capacity).sum()
        ),

        "stock_exceeding_demand": int(
            (stock > demand).sum()
        ),

        "average_stock_to_capacity_ratio": float(
            (stock / capacity).mean()
        ),

        "average_stock_to_demand_ratio": float(
            (stock / demand).mean()
        )
    }


# ==========================================
# COMPARE INDIVIDUAL COLUMNS
# ==========================================

def count_mismatches(old_df, new_df, column):

    if len(old_df) != len(new_df):

        return max(
            len(old_df),
            len(new_df)
        )

    old_values = old_df[column]

    new_values = new_df[column]

    matches = (
        old_values.eq(new_values)
        | (
            old_values.isna()
            & new_values.isna()
        )
    )

    return int((~matches).sum())


# ==========================================
# VERIFY FILE CHECKSUMS
# ==========================================

def verify_report_checksums(report_path, directory=None):

    with open(
        report_path,
        "r",
        encoding="utf-8"
    ) as file:

        report = json.load(file)

    paths = {
        GENERATED_DEMAND_PATH.name:
            GENERATED_DEMAND_PATH,

        MODEL_READY_DATASET_PATH.name:
            MODEL_READY_DATASET_PATH,

        SIMULATION_PROFILE_PATH.name:
            SIMULATION_PROFILE_PATH
    }

    mismatches = 0

    for filename, path in paths.items():

        if directory is not None:

            path = directory / filename

        expected_hash = report[
            "output_files"
        ][filename]["sha256"]

        actual_hash = calculate_sha256(path)

        if expected_hash != actual_hash:

            mismatches += 1

    return mismatches


# ==========================================
# VALIDATE DATASET PRESERVATION
# ==========================================

def validate_comparison(
    old_df,
    new_df,
    old_ready,
    new_ready,
    old_profiles,
    new_profiles,
    old_stats,
    new_stats
):

    results = []

    def add_check(name, checked, errors, description):

        results.append(
            create_result(
                name,
                checked,
                errors,
                description
            )
        )

    # Verify dataset dimensions

    add_check(
        "Historical record count",
        len(new_df),
        abs(
            len(new_df)
            - EXPECTED_GENERATED_RECORDS
        ),
        "Historical record count must remain unchanged."
    )

    add_check(
        "Model-ready record count",
        len(new_ready),
        abs(
            len(new_ready)
            - EXPECTED_MODEL_READY_RECORDS
        ),
        "Model-ready record count must remain unchanged."
    )

    add_check(
        "Historical schema preservation",
        len(new_df.columns),
        int(
            list(old_df.columns)
            != list(new_df.columns)
        ),
        "Historical dataset schema must remain unchanged."
    )

    # Verify primary keys

    same_keys = old_df[
        KEY_COLUMNS
    ].equals(
        new_df[KEY_COLUMNS]
    )

    add_check(
        "Historical NGO-date key preservation",
        len(new_df),
        int(not same_keys),
        "All historical NGO-date keys must match."
    )

    same_ready_keys = old_ready[
        KEY_COLUMNS
    ].equals(
        new_ready[KEY_COLUMNS]
    )

    add_check(
        "Model-ready NGO-date key preservation",
        len(new_ready),
        int(not same_ready_keys),
        "All model-ready NGO-date keys must match."
    )

    add_check(
        "Duplicate historical keys",
        len(new_df),
        new_df.duplicated(
            KEY_COLUMNS
        ).sum(),
        "Historical primary keys must remain unique."
    )

    # Verify every unchanged historical column

    preserved_columns = [
        column
        for column in old_df.columns
        if column != "available_food_stock"
    ]

    for column in preserved_columns:

        add_check(
            f"Preserved column: {column}",
            len(new_df),
            count_mismatches(
                old_df,
                new_df,
                column
            ),
            "Inventory refinement must not change this column."
        )

    # Verify all ML features and targets

    training_columns = (
        MODEL_FEATURES + [TARGET_COLUMN]
    )

    for column in training_columns:

        add_check(
            f"Model-ready preservation: {column}",
            len(new_ready),
            count_mismatches(
                old_ready,
                new_ready,
                column
            ),
            "Model training values must remain unchanged."
        )

    # Verify simulation profiles

    add_check(
        "Simulation profile shape",
        len(new_profiles),
        int(
            new_profiles.shape
            != (300, 11)
        ),
        "Exactly 300 profiles and 11 columns are required."
    )

    add_check(
        "Original simulation profile preservation",
        len(new_profiles),
        int(
            not old_profiles.equals(
                new_profiles[
                    old_profiles.columns
                ]
            )
        ),
        "Existing profile parameters must remain unchanged."
    )

    add_check(
        "Procurement probability range",
        len(new_profiles),
        (
            ~new_profiles[
                "procurement_probability"
            ].between(0.70, 0.95)
        ).sum(),
        "Procurement probability must be within range."
    )

    # Verify inventory quality

    add_check(
        "Nonnegative inventory",
        len(new_df),
        new_stats[
            "negative_stock_records"
        ],
        "Inventory cannot be negative."
    )

    add_check(
        "Inventory within simulated capacity",
        len(new_df),
        new_stats[
            "stock_exceeding_capacity"
        ],
        "Inventory must respect simulated capacity."
    )

    add_check(
        "Average inventory improvement",
        len(new_df),
        int(
            new_stats["average_stock"]
            <= old_stats["average_stock"]
        ),
        "Average inventory should increase."
    )

    add_check(
        "Zero-stock reduction",
        len(new_df),
        int(
            new_stats["zero_stock_records"]
            >= old_stats["zero_stock_records"]
        ),
        "Zero-stock records should decrease."
    )

    add_check(
        "Model-ready missing values",
        len(new_ready),
        new_ready.isna().sum().sum(),
        "Training data must not contain missing values."
    )

    add_check(
        "Finite inventory values",
        len(new_df),
        (
            ~np.isfinite(
                new_df["available_food_stock"]
            )
        ).sum(),
        "Inventory values must be finite."
    )

    # Verify backed-up and refined artifacts

    old_report_path = (
        INITIAL_DATASET_BACKUP_DIR
        / GENERATION_REPORT_PATH.name
    )

    add_check(
        "Backup file checksum integrity",
        3,
        verify_report_checksums(
            old_report_path,
            INITIAL_DATASET_BACKUP_DIR
        ),
        "Backup datasets must match original generation hashes."
    )

    add_check(
        "Refined file checksum integrity",
        3,
        verify_report_checksums(
            GENERATION_REPORT_PATH
        ),
        "Refined datasets must match current generation hashes."
    )

    return results


# ==========================================
# GENERATE COMPARISON SUMMARY
# ==========================================

def create_comparison_summary(
    old_stats,
    new_stats
):

    records = []

    for metric in old_stats:

        old_value = old_stats[metric]

        new_value = new_stats[metric]

        difference = new_value - old_value

        percentage_change = (
            difference / old_value * 100
            if old_value != 0
            else None
        )

        records.append({
            "metric": metric,
            "initial_value": old_value,
            "refined_value": new_value,
            "difference": difference,
            "percentage_change":
                percentage_change
        })

    return pd.DataFrame(records)


# ==========================================
# SAVE REPORTS
# ==========================================

def save_reports(
    results,
    old_stats,
    new_stats,
    comparison
):

    passed = sum(
        result["status"] == "PASSED"
        for result in results
    )

    failed = len(results) - passed

    zero_stock_reduction = (
        old_stats["zero_stock_records"]
        - new_stats["zero_stock_records"]
    )

    relative_reduction = (
        zero_stock_reduction
        / old_stats["zero_stock_records"]
        * 100
        if old_stats["zero_stock_records"] > 0
        else None
    )

    report = {
        "project": "FoodBridge AI",

        "module": "NGO Demand Prediction",

        "stage": "Inventory Refinement Validation",

        "generated_at": datetime.now(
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

        "initial_inventory": old_stats,

        "refined_inventory": new_stats,

        "improvement": {
            "zero_stock_records_reduced":
                zero_stock_reduction,

            "relative_zero_stock_reduction":
                relative_reduction,

            "average_stock_increase":
                new_stats["average_stock"]
                - old_stats["average_stock"]
        },

        "checks": results
    }

    comparison.to_csv(
        INVENTORY_COMPARISON_CSV_PATH,
        index=False
    )

    with open(
        INVENTORY_COMPARISON_REPORT_PATH,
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
        "Comparison report saved: %s",
        INVENTORY_COMPARISON_REPORT_PATH
    )

    logger.info(
        "Comparison summary saved: %s",
        INVENTORY_COMPARISON_CSV_PATH
    )


# ==========================================
# MAIN EXECUTION
# ==========================================

def main():

    try:

        logger.info(
            "Starting independent dataset comparison"
        )

        (
            old_df,
            new_df,
            old_ready,
            new_ready,
            old_profiles,
            new_profiles
        ) = load_datasets()

        old_stats = (
            calculate_inventory_statistics(
                old_df
            )
        )

        new_stats = (
            calculate_inventory_statistics(
                new_df
            )
        )

        results = validate_comparison(
            old_df,
            new_df,
            old_ready,
            new_ready,
            old_profiles,
            new_profiles,
            old_stats,
            new_stats
        )

        comparison = create_comparison_summary(
            old_stats,
            new_stats
        )

        print("\n" + "=" * 90)

        print(
            "FOODBRIDGE AI - DATASET VERSION COMPARISON"
        )

        print("=" * 90)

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

        print("\nINVENTORY COMPARISON")

        print(
            comparison.round(4)
            .to_string(index=False)
        )

        passed = sum(
            result["status"] == "PASSED"
            for result in results
        )

        failed = len(results) - passed

        print("\n" + "=" * 90)

        print("Total checks:", len(results))

        print("Passed:", passed)

        print("Failed:", failed)

        print("=" * 90)

        save_reports(
            results,
            old_stats,
            new_stats,
            comparison
        )

        return 0 if failed == 0 else 1

    except Exception:

        logger.exception(
            "Dataset comparison failed."
        )

        return 1


if __name__ == "__main__":

    sys.exit(main())