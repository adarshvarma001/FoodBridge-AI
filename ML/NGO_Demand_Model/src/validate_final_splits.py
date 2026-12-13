import json
import logging
import sys

from datetime import datetime, timezone
from itertools import combinations

import pandas as pd

from src.config import (
    MODEL_READY_DATASET_PATH,
    GENERATED_DEMAND_PATH,
    FINAL_HISTORY_REPORT_PATH,
    FINAL_SPLIT_REPORT_PATH,
    FINAL_SPLIT_CHECKS_PATH,
    FINAL_SPLIT_SUMMARY_PATH,
    EXPECTED_FINAL_MODEL_READY_SHAPE,
    EXPECTED_NGO_COUNT,
    EXPECTED_CITY_COUNT,
    EXPECTED_SPLIT_RECORDS,
    EXPECTED_SPLIT_DAYS,
    SPLIT_DATE_RANGES,
    MODEL_FEATURES,
    TARGET_COLUMN,
    HISTORY_WARMUP_DAYS,
    REPORTS_DIR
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

    with open(
        FINAL_HISTORY_REPORT_PATH,
        "r",
        encoding="utf-8"
    ) as file:

        report = json.load(file)

    if report["overall_status"] != "PASSED":

        raise ValueError(
            "Historical reconstruction must pass first."
        )

    historical = pd.read_csv(
        GENERATED_DEMAND_PATH
    )

    model_ready = pd.read_csv(
        MODEL_READY_DATASET_PATH
    )

    if model_ready.shape != EXPECTED_FINAL_MODEL_READY_SHAPE:

        raise ValueError(
            "Unexpected model-ready dataset shape."
        )

    for df in [historical, model_ready]:

        df["date"] = pd.to_datetime(
            df["date"],
            format="%Y-%m-%d",
            errors="raise"
        )

        if df.duplicated(KEY_COLUMNS).any():

            raise ValueError(
                "Duplicate NGO-date keys detected."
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
# CREATE CHRONOLOGICAL SPLITS
# ==========================================

def create_chronological_splits(df):

    splits = {}

    for name, dates in SPLIT_DATE_RANGES.items():

        start = pd.Timestamp(
            dates["start"]
        )

        end = pd.Timestamp(
            dates["end"]
        )

        if start > end:

            raise ValueError(
                f"Invalid date range: {name}"
            )

        mask = df["date"].between(
            start,
            end,
            inclusive="both"
        )

        splits[name] = (
            df.loc[mask]
            .copy()
            .reset_index(drop=True)
        )

        logger.info(
            "%s split created: %s",
            name,
            splits[name].shape
        )

    return splits


# ==========================================
# VALIDATE INDIVIDUAL SPLITS
# ==========================================

def validate_individual_splits(
    splits,
    results
):

    for name, df in splits.items():

        expected_records = (
            EXPECTED_SPLIT_RECORDS[name]
        )

        expected_days = (
            EXPECTED_SPLIT_DAYS[name]
        )

        expected_start = pd.Timestamp(
            SPLIT_DATE_RANGES[name]["start"]
        )

        expected_end = pd.Timestamp(
            SPLIT_DATE_RANGES[name]["end"]
        )

        add_check(
            results,
            f"{name}: expected record count",
            len(df),
            abs(len(df) - expected_records),
            "Split must contain the expected records."
        )

        add_check(
            results,
            f"{name}: expected day count",
            df["date"].nunique(),
            abs(
                df["date"].nunique()
                - expected_days
            ),
            "Split must contain the expected dates."
        )

        add_check(
            results,
            f"{name}: start date",
            len(df),
            int(
                df["date"].min()
                != expected_start
            ),
            "Split start date must match configuration."
        )

        add_check(
            results,
            f"{name}: end date",
            len(df),
            int(
                df["date"].max()
                != expected_end
            ),
            "Split end date must match configuration."
        )

        add_check(
            results,
            f"{name}: unique NGO count",
            df["ngo_id"].nunique(),
            abs(
                df["ngo_id"].nunique()
                - EXPECTED_NGO_COUNT
            ),
            "All NGOs must be represented."
        )

        add_check(
            results,
            f"{name}: unique city count",
            df["city"].nunique(),
            abs(
                df["city"].nunique()
                - EXPECTED_CITY_COUNT
            ),
            "All cities must be represented."
        )

        ngo_counts = df.groupby(
            "ngo_id"
        ).size()

        add_check(
            results,
            f"{name}: complete NGO coverage",
            len(ngo_counts),
            (
                ngo_counts != expected_days
            ).sum(),
            "Every NGO must have complete daily coverage."
        )

        daily_counts = df.groupby(
            "date"
        ).size()

        add_check(
            results,
            f"{name}: complete daily coverage",
            len(daily_counts),
            (
                daily_counts != EXPECTED_NGO_COUNT
            ).sum(),
            "Every date must contain all 300 NGOs."
        )

        add_check(
            results,
            f"{name}: duplicate primary keys",
            len(df),
            df.duplicated(KEY_COLUMNS).sum(),
            "NGO-date keys must be unique."
        )

        add_check(
            results,
            f"{name}: missing values",
            len(df),
            df.isna().sum().sum(),
            "Model-ready splits must contain no missing values."
        )

        required_columns = (
            MODEL_FEATURES + [TARGET_COLUMN]
        )

        add_check(
            results,
            f"{name}: required model columns",
            len(required_columns),
            len(
                set(required_columns)
                - set(df.columns)
            ),
            "All features and target must exist."
        )


# ==========================================
# VALIDATE SPLIT SEPARATION
# ==========================================

def validate_split_separation(
    splits,
    results
):

    for first, second in combinations(
        splits.keys(),
        2
    ):

        first_df = splits[first]

        second_df = splits[second]

        first_dates = set(
            first_df["date"]
        )

        second_dates = set(
            second_df["date"]
        )

        overlapping_dates = (
            first_dates.intersection(
                second_dates
            )
        )

        add_check(
            results,
            f"{first}-{second}: date overlap",
            len(first_dates) + len(second_dates),
            len(overlapping_dates),
            "Different splits must not share dates."
        )

        first_keys = pd.MultiIndex.from_frame(
            first_df[KEY_COLUMNS]
        )

        second_keys = pd.MultiIndex.from_frame(
            second_df[KEY_COLUMNS]
        )

        overlapping_keys = (
            first_keys.intersection(
                second_keys
            )
        )

        add_check(
            results,
            f"{first}-{second}: primary key overlap",
            len(first_keys) + len(second_keys),
            len(overlapping_keys),
            "No record may appear in multiple splits."
        )

        add_check(
            results,
            f"{first}-{second}: chronological order",
            len(first_df) + len(second_df),
            int(
                first_df["date"].max()
                >= second_df["date"].min()
            ),
            "Earlier splits must precede later splits."
        )


# ==========================================
# VALIDATE SPLIT BOUNDARIES
# ==========================================

def validate_boundaries(
    splits,
    results
):

    boundaries = [
        ("train", "validation"),
        ("validation", "test")
    ]

    for previous, following in boundaries:

        previous_end = splits[
            previous
        ]["date"].max()

        following_start = splits[
            following
        ]["date"].min()

        gap = (
            following_start
            - previous_end
        ).days

        add_check(
            results,
            f"{previous}-{following}: boundary continuity",
            1,
            int(gap != 1),
            "Adjacent splits must have consecutive dates."
        )


# ==========================================
# VALIDATE COMPLETE DATASET COVERAGE
# ==========================================

def validate_complete_coverage(
    model_ready,
    splits,
    results
):

    combined = pd.concat(
        list(splits.values()),
        ignore_index=True
    )

    add_check(
        results,
        "Combined split record count",
        len(combined),
        abs(
            len(combined)
            - len(model_ready)
        ),
        "Splits must cover the entire model-ready dataset."
    )

    add_check(
        results,
        "Combined split duplicate keys",
        len(combined),
        combined.duplicated(
            KEY_COLUMNS
        ).sum(),
        "Combined splits must contain unique records."
    )

    combined_sorted = combined.sort_values(
        KEY_COLUMNS
    ).reset_index(drop=True)

    original_sorted = model_ready.sort_values(
        KEY_COLUMNS
    ).reset_index(drop=True)

    add_check(
        results,
        "Exact model-ready reconstruction",
        len(combined),
        int(
            not combined_sorted.equals(
                original_sorted
            )
        ),
        "Combined splits must reconstruct the original dataset."
    )


# ==========================================
# VALIDATE WARM-UP EXCLUSION
# ==========================================

def validate_warmup_exclusion(
    historical,
    splits,
    results
):

    history_position = (
        historical.groupby("ngo_id")
        .cumcount()
    )

    warmup = historical.loc[
        history_position < HISTORY_WARMUP_DAYS
    ]

    warmup_keys = pd.MultiIndex.from_frame(
        warmup[KEY_COLUMNS]
    )

    add_check(
        results,
        "Expected warm-up record count",
        len(warmup),
        abs(
            len(warmup)
            - EXPECTED_NGO_COUNT
            * HISTORY_WARMUP_DAYS
        ),
        "Each NGO must contribute 30 warm-up records."
    )

    for name, df in splits.items():

        split_keys = pd.MultiIndex.from_frame(
            df[KEY_COLUMNS]
        )

        overlap = warmup_keys.intersection(
            split_keys
        )

        add_check(
            results,
            f"{name}: warm-up exclusion",
            len(df),
            len(overlap),
            "Warm-up records must not enter model splits."
        )


# ==========================================
# VALIDATE BOUNDARY HISTORICAL CONTEXT
# ==========================================

def validate_historical_context(
    historical,
    splits,
    results
):

    available_history = historical[
        KEY_COLUMNS
    ].copy()

    available_history["prior_days"] = (
        historical.groupby("ngo_id")
        .cumcount()
    )

    for name, df in splits.items():

        first_date = df["date"].min()

        first_day_records = df.loc[
            df["date"].eq(first_date),
            KEY_COLUMNS
        ]

        aligned = first_day_records.merge(
            available_history,
            on=KEY_COLUMNS,
            how="left",
            validate="one_to_one"
        )

        invalid = (
            aligned["prior_days"].isna()
            | (
                aligned["prior_days"]
                < HISTORY_WARMUP_DAYS
            )
        )

        add_check(
            results,
            f"{name}: historical context availability",
            len(aligned),
            invalid.sum(),
            "First-day forecasts require sufficient prior history."
        )


# ==========================================
# CREATE SPLIT SUMMARY
# ==========================================

def create_split_summary(
    splits,
    total_records
):

    summary = []

    for name, df in splits.items():

        summary.append({
            "split": name,

            "start_date": (
                df["date"].min()
                .strftime("%Y-%m-%d")
            ),

            "end_date": (
                df["date"].max()
                .strftime("%Y-%m-%d")
            ),

            "records": int(len(df)),

            "days": int(
                df["date"].nunique()
            ),

            "ngos": int(
                df["ngo_id"].nunique()
            ),

            "cities": int(
                df["city"].nunique()
            ),

            "percentage": round(
                len(df) / total_records * 100,
                4
            ),

            "model_features": len(
                MODEL_FEATURES
            )
        })

    return pd.DataFrame(summary)


# ==========================================
# SAVE VALIDATION REPORTS
# ==========================================

def save_reports(
    results,
    summary,
    source_hashes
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

    report = {
        "project": "FoodBridge AI",

        "module": "NGO Demand Prediction",

        "stage": "Final Chronological Split Validation",

        "validated_at": datetime.now(
            timezone.utc
        ).isoformat(),

        "split_strategy": "CHRONOLOGICAL",

        "forecast_horizon_days": 1,

        "forecast_protocol":
            "ROLLING_ONE_DAY_AHEAD",

        "random_split_used": False,

        "test_set_reserved": True,

        "source_checksums": source_hashes,

        "total_checks": len(results),

        "passed_checks": passed,

        "failed_checks": failed,

        "overall_status": (
            "PASSED"
            if failed == 0
            else "FAILED"
        ),

        "split_summary": summary.to_dict(
            orient="records"
        ),

        "checks": results
    }

    pd.DataFrame(results).to_csv(
        FINAL_SPLIT_CHECKS_PATH,
        index=False
    )

    summary.to_csv(
        FINAL_SPLIT_SUMMARY_PATH,
        index=False
    )

    with open(
        FINAL_SPLIT_REPORT_PATH,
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
        "Split report saved: %s",
        FINAL_SPLIT_REPORT_PATH
    )

    logger.info(
        "Split checks saved: %s",
        FINAL_SPLIT_CHECKS_PATH
    )

    logger.info(
        "Split summary saved: %s",
        FINAL_SPLIT_SUMMARY_PATH
    )


# ==========================================
# MAIN EXECUTION
# ==========================================

def main():

    try:

        logger.info(
            "Starting final chronological split validation"
        )

        source_paths = {
            "historical": GENERATED_DEMAND_PATH,
            "model_ready": MODEL_READY_DATASET_PATH
        }

        source_hashes = {
            name: calculate_sha256(path)
            for name, path in source_paths.items()
        }

        historical, model_ready = (
            load_datasets()
        )

        results = []

        splits = create_chronological_splits(
            model_ready
        )

        validate_individual_splits(
            splits,
            results
        )

        validate_split_separation(
            splits,
            results
        )

        validate_boundaries(
            splits,
            results
        )

        validate_complete_coverage(
            model_ready,
            splits,
            results
        )

        validate_warmup_exclusion(
            historical,
            splits,
            results
        )

        validate_historical_context(
            historical,
            splits,
            results
        )

        for name, path in source_paths.items():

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

        summary = create_split_summary(
            splits,
            len(model_ready)
        )

        print("\n" + "=" * 95)

        print(
            "FOODBRIDGE AI - CHRONOLOGICAL SPLIT VALIDATION"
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

        print("\nCHRONOLOGICAL SPLIT SUMMARY")

        print(
            summary.to_string(
                index=False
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
            summary,
            source_hashes
        )

        return 0 if failed == 0 else 1

    except Exception:

        logger.exception(
            "Chronological split validation failed."
        )

        return 1


if __name__ == "__main__":

    sys.exit(main())