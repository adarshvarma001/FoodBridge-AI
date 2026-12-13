import json
import logging
import sys

from datetime import datetime, timezone

import numpy as np
import pandas as pd

from sklearn.metrics import (
    mean_absolute_error,
    mean_squared_error,
    r2_score
)

from sklearn.model_selection import train_test_split

from src.config import (
    REPORTS_DIR,
    TARGET_COLUMN,
    RANDOM_STATE,
    LEAKAGE_REPORT_PATH,
    CORRELATION_REPORT_PATH,
    BASELINE_REPORT_PATH,
    FEATURE_AUDIT_PATH,
    BASELINE_TEST_FRACTION,
    HIGH_CORRELATION_THRESHOLD,
    FORECAST_KNOWN_FEATURES,
    CONDITIONAL_FEATURES
)

from src.validate_dataset import (
    load_datasets,
    validate_dataset
)


logger = logging.getLogger(__name__)


# ==========================================
# PREPARE DATA
# ==========================================

def prepare_data(demand_df):

    df = demand_df.copy()

    df["date"] = pd.to_datetime(
        df["date"],
        format="%Y-%m-%d",
        errors="raise"
    )

    df = df.sort_values(
        ["ngo_id", "date"]
    ).reset_index(drop=True)

    df["available_history_days"] = (
        df.groupby("ngo_id").cumcount()
    )

    return df


# ==========================================
# FEATURE AVAILABILITY AUDIT
# ==========================================

def audit_feature_availability(df):

    records = []

    for column in df.columns:

        if column == "available_history_days":
            continue

        if column == TARGET_COLUMN:

            status = "TARGET_ONLY"

            reason = (
                "Future demand cannot be used "
                "as an input feature."
            )

        elif column in CONDITIONAL_FEATURES:

            status = "REQUIRES_TIMESTAMP"

            reason = (
                "Availability at forecast cutoff "
                "must be established."
            )

        elif column == "is_holiday":

            status = "REQUIRES_CORRECTION"

            reason = (
                "Existing city-date holiday "
                "inconsistency must be corrected."
            )

        elif column == "ngo_id":

            status = "IDENTIFIER"

            reason = (
                "Used for grouping and entity lookup; "
                "may be evaluated as a categorical feature."
            )

        elif column == "date":

            status = "TEMPORAL_KEY"

            reason = (
                "Used for chronological splitting "
                "and calendar feature generation."
            )

        elif column in FORECAST_KNOWN_FEATURES:

            status = "CANDIDATE_FEATURE"

            reason = (
                "Available or derivable before "
                "the forecast, subject to data contract."
            )

        else:

            status = "REVIEW_REQUIRED"

            reason = "Feature requires further review."

        records.append({
            "feature": column,
            "status": status,
            "reason": reason
        })

    return pd.DataFrame(records)


# ==========================================
# CORRELATION ANALYSIS
# ==========================================

def analyze_correlations(df):

    numeric_df = df.select_dtypes(
        include=[np.number]
    ).drop(
        columns=["available_history_days"],
        errors="ignore"
    )

    correlations = numeric_df.corr()[
        TARGET_COLUMN
    ].drop(TARGET_COLUMN)

    result = pd.DataFrame({
        "feature": correlations.index,
        "pearson_correlation": correlations.values
    })

    result["absolute_correlation"] = (
        result["pearson_correlation"].abs()
    )

    result["review_required"] = (
        result["absolute_correlation"]
        >= HIGH_CORRELATION_THRESHOLD
    )

    return result.sort_values(
        "absolute_correlation",
        ascending=False
    ).reset_index(drop=True)


# ==========================================
# HISTORICAL FEATURE LEAKAGE CHECK
# ==========================================

def audit_historical_features(df):

    grouped = df.groupby(
        "ngo_id",
        sort=False
    )[TARGET_COLUMN]

    calculated_features = {
        "previous_day_demand": grouped.shift(1),

        "previous_week_avg_demand": (
            grouped.transform(
                lambda series:
                series.shift(1).rolling(
                    7,
                    min_periods=1
                ).mean()
            )
        ),

        "previous_month_avg_demand": (
            grouped.transform(
                lambda series:
                series.shift(1).rolling(
                    30,
                    min_periods=1
                ).mean()
            )
        )
    }

    results = []

    for feature, expected in (
        calculated_features.items()
    ):

        valid = expected.notna()

        difference = (
            df.loc[valid, feature]
            - expected.loc[valid]
        ).abs()

        mismatches = int(
            (difference > 0.005001).sum()
        )

        results.append({
            "feature": feature,
            "records_checked": int(valid.sum()),
            "excluded_records": int((~valid).sum()),
            "mismatches": mismatches,
            "status": (
                "PASSED"
                if mismatches == 0
                else "FAILED"
            )
        })

    return results


# ==========================================
# CHRONOLOGICAL SPLIT
# ==========================================

def create_chronological_split(df):

    dates = np.sort(
        df["date"].unique()
    )

    test_days = max(
        1,
        int(
            np.ceil(
                len(dates) * BASELINE_TEST_FRACTION
            )
        )
    )

    if test_days >= len(dates):

        raise ValueError(
            "Insufficient dates for temporal splitting."
        )

    cutoff = pd.Timestamp(
        dates[-test_days]
    )

    train_df = df.loc[
        df["date"] < cutoff
    ].copy()

    test_df = df.loc[
        df["date"] >= cutoff
    ].copy()

    assert (
        train_df["date"].max()
        < test_df["date"].min()
    )

    return train_df, test_df


# ==========================================
# FORECASTING METRICS
# ==========================================

def calculate_metrics(actual, predicted):

    actual = np.asarray(
        actual,
        dtype=float
    )

    predicted = np.asarray(
        predicted,
        dtype=float
    )

    absolute_error = np.abs(
        actual - predicted
    )

    denominator = np.abs(actual).sum()

    return {
        "mae": round(
            float(
                mean_absolute_error(
                    actual,
                    predicted
                )
            ),
            4
        ),

        "rmse": round(
            float(
                np.sqrt(
                    mean_squared_error(
                        actual,
                        predicted
                    )
                )
            ),
            4
        ),

        "r2": round(
            float(
                r2_score(
                    actual,
                    predicted
                )
            ),
            6
        ),

        "wape_percent": (
            round(
                float(
                    absolute_error.sum()
                    / denominator * 100
                ),
                4
            )
            if denominator > 0
            else None
        ),

        "mean_bias": round(
            float(
                (predicted - actual).mean()
            ),
            4
        )
    }


# ==========================================
# BASELINE FORECASTING
# ==========================================

def evaluate_baselines(train_df, test_df):

    actual = test_df[TARGET_COLUMN]

    baselines = {
        "Previous Day": (
            test_df["previous_day_demand"]
        ),

        "Previous 7-Day Average": (
            test_df["previous_week_avg_demand"]
        ),

        "Previous 30-Day Average": (
            test_df["previous_month_avg_demand"]
        ),

        "Global Training Mean": np.full(
            len(test_df),
            train_df[TARGET_COLUMN].mean()
        )
    }

    ngo_training_mean = (
        train_df.groupby("ngo_id")[
            TARGET_COLUMN
        ].mean()
    )

    baselines["NGO Historical Mean"] = (
        test_df["ngo_id"]
        .map(ngo_training_mean)
        .fillna(
            train_df[TARGET_COLUMN].mean()
        )
    )

    results = []

    for name, predictions in baselines.items():

        metrics = calculate_metrics(
            actual,
            predictions
        )

        results.append({
            "baseline": name,
            "test_records": len(test_df),
            **metrics
        })

    return pd.DataFrame(results).sort_values(
        "mae"
    ).reset_index(drop=True)


# ==========================================
# SPLIT STRATEGY AUDIT
# ==========================================

def audit_split_strategies(df):

    chronological_train, chronological_test = (
        create_chronological_split(df)
    )

    random_train, random_test = train_test_split(
        df,
        test_size=BASELINE_TEST_FRACTION,
        random_state=RANDOM_STATE
    )

    results = []

    strategies = {
        "Chronological": (
            chronological_train,
            chronological_test
        ),

        "Random": (
            random_train,
            random_test
        )
    }

    for name, (train, test) in strategies.items():

        train_dates = set(train["date"])
        test_dates = set(test["date"])

        overlapping_dates = len(
            train_dates.intersection(test_dates)
        )

        future_training_records = int(
            (
                train["date"]
                > test["date"].min()
            ).sum()
        )

        results.append({
            "strategy": name,
            "train_records": len(train),
            "test_records": len(test),

            "train_start": str(
                train["date"].min().date()
            ),

            "train_end": str(
                train["date"].max().date()
            ),

            "test_start": str(
                test["date"].min().date()
            ),

            "test_end": str(
                test["date"].max().date()
            ),

            "overlapping_dates": overlapping_dates,

            "training_records_after_first_test_date":
                future_training_records,

            "temporal_order_valid": bool(
                train["date"].max()
                < test["date"].min()
            )
        })

    return (
        results,
        chronological_train,
        chronological_test
    )


# ==========================================
# TARGET DISTRIBUTION AUDIT
# ==========================================

def audit_target_distribution(df):

    target = df[TARGET_COLUMN]

    minimum = target.min()
    maximum = target.max()

    max_count = int(
        (target == maximum).sum()
    )

    min_count = int(
        (target == minimum).sum()
    )

    most_common = (
        target.value_counts()
        .head(10)
    )

    return {
        "minimum_target": int(minimum),
        "maximum_target": int(maximum),

        "records_at_minimum": min_count,

        "records_at_maximum": max_count,

        "percentage_at_maximum": round(
            max_count / len(df) * 100,
            4
        ),

        "unique_target_values": int(
            target.nunique()
        ),

        "most_frequent_targets": [
            {
                "demand": int(value),
                "frequency": int(count)
            }

            for value, count in most_common.items()
        ]
    }


# ==========================================
# LOGICAL RELATIONSHIP AUDIT
# ==========================================

def audit_logical_relationships(df):

    demand = df[TARGET_COLUMN]

    capacity = df["daily_capacity_meals"]

    stock = df["available_food_stock"]

    beneficiaries = df["current_beneficiaries"]

    valid_beneficiaries = beneficiaries > 0

    meals_per_beneficiary = (
        demand.loc[valid_beneficiaries]
        / beneficiaries.loc[valid_beneficiaries]
    )

    return {
        "demand_exceeds_capacity": int(
            (demand > capacity).sum()
        ),

        "stock_exceeds_demand": int(
            (stock > demand).sum()
        ),

        "stock_exceeds_capacity": int(
            (stock > capacity).sum()
        ),

        "zero_beneficiary_records": int(
            (beneficiaries == 0).sum()
        ),

        "minimum_meals_per_beneficiary": (
            round(
                float(meals_per_beneficiary.min()),
                4
            )
            if valid_beneficiaries.any()
            else None
        ),

        "maximum_meals_per_beneficiary": (
            round(
                float(meals_per_beneficiary.max()),
                4
            )
            if valid_beneficiaries.any()
            else None
        ),

        "average_meals_per_beneficiary": (
            round(
                float(meals_per_beneficiary.mean()),
                4
            )
            if valid_beneficiaries.any()
            else None
        ),

        "records_above_three_meals_per_beneficiary":
            int(
                (meals_per_beneficiary > 3).sum()
            ),

        "records_without_full_month_history": int(
            (
                df["available_history_days"] < 30
            ).sum()
        )
    }


# ==========================================
# DISPLAY RESULTS
# ==========================================

def display_results(
    features,
    correlations,
    historical_checks,
    baselines,
    split_audit,
    target_audit,
    logical_audit
):

    sections = {
        "FEATURE AVAILABILITY": features,

        "FEATURE-TARGET CORRELATION":
            correlations,

        "HISTORICAL FEATURE AUDIT":
            pd.DataFrame(historical_checks),

        "BASELINE FORECASTING":
            baselines,

        "SPLIT STRATEGY AUDIT":
            pd.DataFrame(split_audit)
    }

    print("\n" + "=" * 85)
    print("FOODBRIDGE AI - DATA LEAKAGE AUDIT")
    print("=" * 85)

    for title, table in sections.items():

        print("\n" + "-" * 85)
        print(title)
        print("-" * 85)

        print(table.to_string(index=False))

    print("\nTARGET DISTRIBUTION AUDIT")

    print(
        json.dumps(
            target_audit,
            indent=4
        )
    )

    print("\nLOGICAL RELATIONSHIP AUDIT")

    print(
        json.dumps(
            logical_audit,
            indent=4
        )
    )


# ==========================================
# SAVE REPORTS
# ==========================================

def save_reports(
    features,
    correlations,
    historical_checks,
    baselines,
    split_audit,
    target_audit,
    logical_audit
):

    REPORTS_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    features.to_csv(
        FEATURE_AUDIT_PATH,
        index=False
    )

    correlations.to_csv(
        CORRELATION_REPORT_PATH,
        index=False
    )

    baselines.to_csv(
        BASELINE_REPORT_PATH,
        index=False
    )

    report = {
        "project": "FoodBridge AI",

        "module": "NGO Demand Prediction",

        "validation_stage": "Data Leakage Audit",

        "generated_at": datetime.now(
            timezone.utc
        ).isoformat(),

        "audit_status": "COMPLETED",

        "training_readiness": "REVIEW_REQUIRED",

        "feature_availability":
            features.to_dict(orient="records"),

        "correlation_analysis": json.loads(
            correlations.to_json(
                orient="records"
            )
        ),

        "historical_feature_checks":
            historical_checks,

        "baseline_forecasting":
            baselines.to_dict(orient="records"),

        "split_strategy_audit":
            split_audit,

        "target_distribution":
            target_audit,

        "logical_relationships":
            logical_audit
    }

    with open(
        LEAKAGE_REPORT_PATH,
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
        LEAKAGE_REPORT_PATH
    )


# ==========================================
# MAIN EXECUTION
# ==========================================

def main():

    try:

        logger.info(
            "Starting data leakage audit"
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

        df = prepare_data(
            datasets["ngo_demand"]
        )

        features = audit_feature_availability(df)

        correlations = analyze_correlations(df)

        historical_checks = (
            audit_historical_features(df)
        )

        (
            split_audit,
            train_df,
            test_df
        ) = audit_split_strategies(df)

        if any(
            check["status"] != "PASSED"
            for check in historical_checks
        ):

            raise ValueError(
                "Historical features are inconsistent. "
                "Baseline evaluation cannot proceed."
            )

        baselines = evaluate_baselines(
            train_df,
            test_df
        )

        target_audit = (
            audit_target_distribution(df)
        )

        logical_audit = (
            audit_logical_relationships(df)
        )

        display_results(
            features,
            correlations,
            historical_checks,
            baselines,
            split_audit,
            target_audit,
            logical_audit
        )

        save_reports(
            features,
            correlations,
            historical_checks,
            baselines,
            split_audit,
            target_audit,
            logical_audit
        )

        logger.info(
            "Data leakage audit completed."
        )

        logger.warning(
            "Review findings before model training."
        )

        return 0

    except Exception:

        logger.exception(
            "Data leakage audit failed."
        )

        return 1


if __name__ == "__main__":

    sys.exit(main())