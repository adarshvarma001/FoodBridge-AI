import json
import logging
import sys

from datetime import datetime, timezone

import numpy as np
import pandas as pd

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import seaborn as sns

from scipy.stats import ks_2samp

from src.config import (
    MODEL_READY_DATASET_PATH,
    FINAL_LEAKAGE_REPORT_PATH,
    FINAL_STATISTICAL_REPORT_PATH,
    FINAL_NUMERICAL_STATS_PATH,
    FINAL_CATEGORICAL_STATS_PATH,
    FINAL_OUTLIER_REPORT_PATH,
    FINAL_DISTRIBUTION_DRIFT_PATH,
    FINAL_STATISTICAL_FIGURES_DIR,
    MODEL_NUMERICAL_FEATURES,
    MODEL_CATEGORICAL_FEATURES,
    MODEL_FEATURES,
    TARGET_COLUMN,
    SPLIT_DATE_RANGES,
    EXPECTED_SPLIT_RECORDS,
    IQR_MULTIPLIER,
    DRIFT_MODERATE_THRESHOLD,
    DRIFT_HIGH_THRESHOLD,
    REPORTS_DIR
)

from src.generate_dataset import calculate_sha256


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S"
)

logger = logging.getLogger(__name__)

sns.set_theme(style="whitegrid")

NUMERICAL_COLUMNS = MODEL_NUMERICAL_FEATURES + [
    "available_food_stock",
    "days_since_last_donation",
    TARGET_COLUMN
]


# ==========================================
# LOAD AND VERIFY DATASETS
# ==========================================

def load_datasets():

    with open(
        FINAL_LEAKAGE_REPORT_PATH,
        "r",
        encoding="utf-8"
    ) as file:

        leakage_report = json.load(file)

    if leakage_report["overall_status"] != "PASSED":

        raise ValueError(
            "Final leakage audit must pass first."
        )

    source_hash = calculate_sha256(
        MODEL_READY_DATASET_PATH
    )

    if source_hash != leakage_report[
        "source_checksums"
    ]["model_ready"]:

        raise ValueError(
            "Dataset checksum changed after leakage audit."
        )

    df = pd.read_csv(
        MODEL_READY_DATASET_PATH
    )

    df["date"] = pd.to_datetime(
        df["date"],
        format="%Y-%m-%d",
        errors="raise"
    )

    splits = {}

    for name in ["train", "validation"]:

        dates = SPLIT_DATE_RANGES[name]

        mask = df["date"].between(
            pd.Timestamp(dates["start"]),
            pd.Timestamp(dates["end"])
        )

        splits[name] = (
            df.loc[mask]
            .copy()
            .reset_index(drop=True)
        )

        if len(splits[name]) != EXPECTED_SPLIT_RECORDS[name]:

            raise ValueError(
                f"Unexpected record count: {name}"
            )

        logger.info(
            "%s dataset loaded: %s",
            name,
            splits[name].shape
        )

    return (
        splits["train"],
        splits["validation"],
        source_hash
    )


# ==========================================
# NUMERICAL STATISTICS
# ==========================================

def calculate_numerical_statistics(
    train,
    validation
):

    records = []

    for split_name, df in [
        ("train", train),
        ("validation", validation)
    ]:

        for feature in NUMERICAL_COLUMNS:

            values = df[feature]

            records.append({
                "split": split_name,
                "feature": feature,
                "count": int(values.count()),
                "missing": int(values.isna().sum()),
                "mean": float(values.mean()),
                "median": float(values.median()),
                "std": float(values.std()),
                "variance": float(values.var()),
                "minimum": float(values.min()),
                "q1": float(values.quantile(0.25)),
                "q3": float(values.quantile(0.75)),
                "maximum": float(values.max()),
                "skewness": float(values.skew()),
                "kurtosis": float(values.kurt()),
                "unique_values": int(values.nunique()),
                "zero_values": int(values.eq(0).sum())
            })

    return pd.DataFrame(records)


# ==========================================
# CATEGORICAL STATISTICS
# ==========================================

def calculate_categorical_statistics(
    train,
    validation
):

    records = []

    for split_name, df in [
        ("train", train),
        ("validation", validation)
    ]:

        for feature in MODEL_CATEGORICAL_FEATURES:

            counts = df[feature].value_counts(
                dropna=False
            )

            for category, count in counts.items():

                records.append({
                    "split": split_name,
                    "feature": feature,
                    "category": str(category),
                    "count": int(count),
                    "percentage": round(
                        count / len(df) * 100,
                        6
                    )
                })

    return pd.DataFrame(records)


# ==========================================
# OUTLIER ANALYSIS
# ==========================================

def analyze_outliers(
    train,
    validation
):

    records = []

    continuous_columns = [
        "daily_capacity_meals",
        "current_beneficiaries",
        "previous_day_demand",
        "previous_week_avg_demand",
        "previous_month_avg_demand",
        "available_food_stock",
        "days_since_last_donation",
        TARGET_COLUMN
    ]

    for feature in continuous_columns:

        q1 = train[feature].quantile(0.25)

        q3 = train[feature].quantile(0.75)

        iqr = q3 - q1

        lower_bound = q1 - IQR_MULTIPLIER * iqr

        upper_bound = q3 + IQR_MULTIPLIER * iqr

        for split_name, df in [
            ("train", train),
            ("validation", validation)
        ]:

            lower = df[feature].lt(lower_bound)

            upper = df[feature].gt(upper_bound)

            outliers = lower | upper

            records.append({
                "split": split_name,
                "feature": feature,
                "training_q1": float(q1),
                "training_q3": float(q3),
                "training_iqr": float(iqr),
                "lower_bound": float(lower_bound),
                "upper_bound": float(upper_bound),
                "lower_outliers": int(lower.sum()),
                "upper_outliers": int(upper.sum()),
                "total_outliers": int(outliers.sum()),
                "outlier_percentage": round(
                    outliers.mean() * 100,
                    6
                ),
                "action": "RETAIN_FOR_REVIEW"
            })

    return pd.DataFrame(records)


# ==========================================
# POPULATION STABILITY INDEX
# ==========================================

def calculate_psi(
    train_values,
    validation_values
):

    train_values = np.asarray(
        train_values,
        dtype=float
    )

    validation_values = np.asarray(
        validation_values,
        dtype=float
    )

    unique_values = np.unique(train_values)

    if len(unique_values) <= 20:

        categories = np.union1d(
            unique_values,
            np.unique(validation_values)
        )

        train_distribution = np.array([
            np.mean(train_values == value)
            for value in categories
        ])

        validation_distribution = np.array([
            np.mean(validation_values == value)
            for value in categories
        ])

    else:

        quantiles = np.quantile(
            train_values,
            np.linspace(0, 1, 11)
        )

        edges = np.unique(quantiles)

        edges = np.concatenate([
            [-np.inf],
            edges[1:-1],
            [np.inf]
        ])

        train_counts = np.histogram(
            train_values,
            bins=edges
        )[0]

        validation_counts = np.histogram(
            validation_values,
            bins=edges
        )[0]

        train_distribution = (
            train_counts / len(train_values)
        )

        validation_distribution = (
            validation_counts / len(validation_values)
        )

    epsilon = 1e-6

    train_distribution = np.maximum(
        train_distribution,
        epsilon
    )

    validation_distribution = np.maximum(
        validation_distribution,
        epsilon
    )

    train_distribution /= train_distribution.sum()

    validation_distribution /= (
        validation_distribution.sum()
    )

    psi = np.sum(
        (
            validation_distribution
            - train_distribution
        )
        * np.log(
            validation_distribution
            / train_distribution
        )
    )

    return float(psi)


# ==========================================
# DISTRIBUTION DRIFT ANALYSIS
# ==========================================

def analyze_distribution_drift(
    train,
    validation
):

    records = []

    for feature in NUMERICAL_COLUMNS:

        train_values = train[feature]

        validation_values = validation[feature]

        psi = calculate_psi(
            train_values,
            validation_values
        )

        ks_result = ks_2samp(
            train_values,
            validation_values,
            method="asymp"
        )

        if psi >= DRIFT_HIGH_THRESHOLD:

            status = "HIGH_DRIFT"

        elif psi >= DRIFT_MODERATE_THRESHOLD:

            status = "MODERATE_DRIFT"

        else:

            status = "LOW_DRIFT"

        records.append({
            "feature": feature,
            "feature_type": "NUMERICAL",
            "train_mean": float(
                train_values.mean()
            ),
            "validation_mean": float(
                validation_values.mean()
            ),
            "psi": psi,
            "ks_statistic": float(
                ks_result.statistic
            ),
            "ks_pvalue": float(
                ks_result.pvalue
            ),
            "status": status
        })

    for feature in MODEL_CATEGORICAL_FEATURES:

        categories = sorted(
            set(train[feature])
            | set(validation[feature])
        )

        train_distribution = (
            train[feature]
            .value_counts(normalize=True)
            .reindex(categories, fill_value=0)
            .to_numpy()
        )

        validation_distribution = (
            validation[feature]
            .value_counts(normalize=True)
            .reindex(categories, fill_value=0)
            .to_numpy()
        )

        epsilon = 1e-6

        p = np.maximum(
            train_distribution,
            epsilon
        )

        q = np.maximum(
            validation_distribution,
            epsilon
        )

        p /= p.sum()

        q /= q.sum()

        psi = float(
            np.sum(
                (q - p) * np.log(q / p)
            )
        )

        if psi >= DRIFT_HIGH_THRESHOLD:

            status = "HIGH_DRIFT"

        elif psi >= DRIFT_MODERATE_THRESHOLD:

            status = "MODERATE_DRIFT"

        else:

            status = "LOW_DRIFT"

        records.append({
            "feature": feature,
            "feature_type": "CATEGORICAL",
            "train_mean": None,
            "validation_mean": None,
            "psi": psi,
            "ks_statistic": None,
            "ks_pvalue": None,
            "status": status
        })

    return (
        pd.DataFrame(records)
        .sort_values("psi", ascending=False)
        .reset_index(drop=True)
    )


# ==========================================
# DEMAND AND INVENTORY ANALYSIS
# ==========================================

def analyze_operational_statistics(df):

    demand = df[TARGET_COLUMN]

    capacity = df["daily_capacity_meals"]

    stock = df["available_food_stock"]

    unmet_demand = (
        demand - stock
    ).clip(lower=0)

    beyond_capacity = (
        demand - capacity
    ).clip(lower=0)

    allocatable_requirement = (
        np.minimum(demand, capacity) - stock
    ).clip(lower=0)

    return {
        "records": int(len(df)),
        "total_demand": int(demand.sum()),
        "mean_demand": float(demand.mean()),
        "median_demand": float(demand.median()),
        "minimum_demand": int(demand.min()),
        "maximum_demand": int(demand.max()),
        "mean_capacity": float(capacity.mean()),
        "mean_stock": float(stock.mean()),
        "median_stock": float(stock.median()),
        "zero_stock_records": int(stock.eq(0).sum()),
        "zero_stock_percentage": float(
            stock.eq(0).mean() * 100
        ),
        "demand_exceeding_capacity_records": int(
            demand.gt(capacity).sum()
        ),
        "demand_exceeding_capacity_percentage": float(
            demand.gt(capacity).mean() * 100
        ),
        "stock_exceeding_capacity_records": int(
            stock.gt(capacity).sum()
        ),
        "stock_exceeding_demand_records": int(
            stock.gt(demand).sum()
        ),
        "total_snapshot_unmet_demand": float(
            unmet_demand.sum()
        ),
        "total_demand_beyond_capacity": float(
            beyond_capacity.sum()
        ),
        "total_snapshot_allocatable_requirement": float(
            allocatable_requirement.sum()
        ),
        "mean_meals_per_beneficiary": float(
            (
                demand
                / df["current_beneficiaries"]
            ).mean()
        )
    }


# ==========================================
# GROUPED DEMAND STATISTICS
# ==========================================

def create_grouped_statistics(df):

    groupings = {
        "city": ["city"],
        "ngo_type": ["ngo_type"],
        "beneficiary_group": ["beneficiary_group"],
        "monthly": ["year", "month"],
        "yearly": ["year"],
        "weekday": ["day_of_week"],
        "weekend": ["is_weekend"],
        "holiday": ["is_holiday"]
    }

    data = df.copy()

    data["year"] = data["date"].dt.year

    summaries = {}

    for name, columns in groupings.items():

        summary = (
            data.groupby(columns)
            .agg(
                records=(TARGET_COLUMN, "size"),
                total_demand=(TARGET_COLUMN, "sum"),
                average_demand=(TARGET_COLUMN, "mean"),
                median_demand=(TARGET_COLUMN, "median"),
                demand_std=(TARGET_COLUMN, "std"),
                average_capacity=(
                    "daily_capacity_meals", "mean"
                ),
                average_stock=(
                    "available_food_stock", "mean"
                )
            )
            .reset_index()
        )

        summaries[name] = summary

    return summaries


# ==========================================
# SAVE FIGURE HELPER
# ==========================================

def save_figure(filename):

    plt.tight_layout()

    path = (
        FINAL_STATISTICAL_FIGURES_DIR
        / filename
    )

    plt.savefig(
        path,
        dpi=200,
        bbox_inches="tight"
    )

    plt.close()

    logger.info(
        "Figure saved: %s",
        filename
    )


# ==========================================
# GENERATE STATISTICAL VISUALIZATIONS
# ==========================================

def generate_visualizations(
    train,
    validation,
    grouped,
    drift,
    outliers
):

    FINAL_STATISTICAL_FIGURES_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    # 1. Target distribution

    plt.figure(figsize=(12, 6))

    sns.histplot(
        train[TARGET_COLUMN],
        bins=60,
        stat="density",
        kde=True,
        label="Training",
        alpha=0.45
    )

    sns.histplot(
        validation[TARGET_COLUMN],
        bins=60,
        stat="density",
        kde=True,
        label="Validation",
        alpha=0.45
    )

    plt.title("Meal Demand Distribution")
    plt.xlabel("Expected meal demand")
    plt.legend()

    save_figure("01_target_distribution.png")

    # 2. Training correlation heatmap

    plt.figure(figsize=(13, 10))

    correlation = train[
        MODEL_NUMERICAL_FEATURES
        + [TARGET_COLUMN]
    ].corr()

    sns.heatmap(
        correlation,
        annot=True,
        fmt=".2f",
        cmap="coolwarm",
        center=0
    )

    plt.title("Training Feature Correlation")

    save_figure("02_correlation_heatmap.png")

    # 3. City-wise demand

    plt.figure(figsize=(12, 9))

    city_summary = grouped["city"].sort_values(
        "average_demand",
        ascending=False
    )

    sns.barplot(
        data=city_summary,
        x="average_demand",
        y="city"
    )

    plt.title("Average Meal Demand by City")
    plt.xlabel("Average daily demand per NGO")

    save_figure("03_city_demand.png")

    # 4. NGO type demand

    plt.figure(figsize=(12, 6))

    sns.barplot(
        data=grouped["ngo_type"].sort_values(
            "average_demand",
            ascending=False
        ),
        x="average_demand",
        y="ngo_type"
    )

    plt.title("Average Demand by NGO Type")

    save_figure("04_ngo_type_demand.png")

    # 5. Beneficiary group demand

    plt.figure(figsize=(12, 6))

    sns.barplot(
        data=grouped["beneficiary_group"],
        x="average_demand",
        y="beneficiary_group"
    )

    plt.title("Demand by Beneficiary Group")

    save_figure("05_beneficiary_group_demand.png")

    # 6. Monthly demand trend

    monthly = grouped["monthly"].copy()

    monthly["period"] = pd.to_datetime({
        "year": monthly["year"],
        "month": monthly["month"],
        "day": 1
    })

    plt.figure(figsize=(14, 6))

    plt.plot(
        monthly["period"],
        monthly["average_demand"],
        marker="o"
    )

    plt.axvline(
        pd.Timestamp(
            SPLIT_DATE_RANGES["validation"]["start"]
        ),
        linestyle="--",
        label="Validation starts"
    )

    plt.title("Monthly Average NGO Demand")
    plt.xlabel("Month")
    plt.ylabel("Average meal demand")
    plt.xticks(rotation=45)
    plt.legend()

    save_figure("06_monthly_demand_trend.png")

    # 7. Weekday demand

    weekday = grouped["weekday"].copy()

    weekday["weekday"] = weekday[
        "day_of_week"
    ].map({
        0: "Monday",
        1: "Tuesday",
        2: "Wednesday",
        3: "Thursday",
        4: "Friday",
        5: "Saturday",
        6: "Sunday"
    })

    plt.figure(figsize=(11, 6))

    sns.barplot(
        data=weekday,
        x="weekday",
        y="average_demand"
    )

    plt.title("Average Demand by Weekday")
    plt.xticks(rotation=30)

    save_figure("07_weekday_demand.png")

    # 8. Holiday demand

    holiday = grouped["holiday"].copy()

    holiday["day_type"] = holiday[
        "is_holiday"
    ].map({
        0: "Regular day",
        1: "Holiday"
    })

    plt.figure(figsize=(8, 6))

    sns.barplot(
        data=holiday,
        x="day_type",
        y="average_demand"
    )

    plt.title("Holiday versus Regular Day Demand")

    save_figure("08_holiday_demand.png")

    # 9. Demand versus capacity

    sample = train.sample(
        n=min(5000, len(train)),
        random_state=42
    )

    plt.figure(figsize=(10, 7))

    sns.scatterplot(
        data=sample,
        x="daily_capacity_meals",
        y=TARGET_COLUMN,
        alpha=0.3
    )

    maximum = max(
        sample["daily_capacity_meals"].max(),
        sample[TARGET_COLUMN].max()
    )

    plt.plot(
        [0, maximum],
        [0, maximum],
        linestyle="--",
        label="Demand equals capacity"
    )

    plt.title("Demand versus NGO Capacity")
    plt.legend()

    save_figure("09_demand_vs_capacity.png")

    # 10. Inventory distribution

    plt.figure(figsize=(12, 6))

    sns.histplot(
        train["available_food_stock"],
        bins=50
    )

    plt.title("Available Food Stock Distribution")
    plt.xlabel("Stock in meal equivalents")

    save_figure("10_inventory_distribution.png")

    # 11. Feature distribution drift

    plt.figure(figsize=(12, 8))

    sns.barplot(
        data=drift,
        x="psi",
        y="feature"
    )

    plt.axvline(
        DRIFT_MODERATE_THRESHOLD,
        linestyle="--",
        label="Moderate threshold"
    )

    plt.axvline(
        DRIFT_HIGH_THRESHOLD,
        linestyle=":",
        label="High threshold"
    )

    plt.title("Training versus Validation Drift")
    plt.legend()

    save_figure("11_distribution_drift.png")

    # 12. Outlier analysis

    plt.figure(figsize=(13, 7))

    sns.barplot(
        data=outliers,
        x="outlier_percentage",
        y="feature",
        hue="split"
    )

    plt.title("IQR Outlier Distribution")

    save_figure("12_outlier_analysis.png")


# ==========================================
# SAVE REPORTS
# ==========================================

def save_reports(
    numerical_stats,
    categorical_stats,
    outliers,
    drift,
    grouped,
    operational_stats,
    source_hash
):

    REPORTS_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    numerical_stats.to_csv(
        FINAL_NUMERICAL_STATS_PATH,
        index=False
    )

    categorical_stats.to_csv(
        FINAL_CATEGORICAL_STATS_PATH,
        index=False
    )

    outliers.to_csv(
        FINAL_OUTLIER_REPORT_PATH,
        index=False
    )

    drift.to_csv(
        FINAL_DISTRIBUTION_DRIFT_PATH,
        index=False
    )

    grouped_files = []

    for name, summary in grouped.items():

        path = (
            REPORTS_DIR
            / f"final_{name}_demand_statistics.csv"
        )

        summary.to_csv(
            path,
            index=False
        )

        grouped_files.append(path.name)

    report = {
        "project": "FoodBridge AI",
        "module": "NGO Demand Prediction",
        "stage": "Final Statistical Distribution Analysis",
        "generated_at": datetime.now(
            timezone.utc
        ).isoformat(),
        "dataset_type": "SYNTHETIC",
        "analysis_scope": [
            "train",
            "validation"
        ],
        "test_statistics_calculated": False,
        "source_sha256": source_hash,
        "model_feature_count": len(MODEL_FEATURES),
        "numerical_columns_analyzed": len(
            NUMERICAL_COLUMNS
        ),
        "categorical_features_analyzed": len(
            MODEL_CATEGORICAL_FEATURES
        ),
        "operational_statistics": operational_stats,
        "drift_summary": {
            "low_drift": int(
                drift["status"].eq("LOW_DRIFT").sum()
            ),
            "moderate_drift": int(
                drift["status"].eq("MODERATE_DRIFT").sum()
            ),
            "high_drift": int(
                drift["status"].eq("HIGH_DRIFT").sum()
            ),
            "high_drift_features": drift.loc[
                drift["status"].eq("HIGH_DRIFT"),
                "feature"
            ].tolist()
        },
        "outlier_policy": "RETAIN_FOR_REVIEW",
        "outliers_removed": False,
        "grouped_report_files": grouped_files,
        "figures_generated": 12,
        "overall_status": "COMPLETED"
    }

    with open(
        FINAL_STATISTICAL_REPORT_PATH,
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
        "Statistical analysis report saved: %s",
        FINAL_STATISTICAL_REPORT_PATH
    )


# ==========================================
# MAIN EXECUTION
# ==========================================

def main():

    try:

        logger.info(
            "Starting final statistical distribution analysis"
        )

        train, validation, source_hash = (
            load_datasets()
        )

        combined = pd.concat(
            [train, validation],
            ignore_index=True
        )

        numerical_stats = (
            calculate_numerical_statistics(
                train,
                validation
            )
        )

        categorical_stats = (
            calculate_categorical_statistics(
                train,
                validation
            )
        )

        outliers = analyze_outliers(
            train,
            validation
        )

        drift = analyze_distribution_drift(
            train,
            validation
        )

        operational_stats = {
            "train": analyze_operational_statistics(
                train
            ),
            "validation": analyze_operational_statistics(
                validation
            ),
            "combined": analyze_operational_statistics(
                combined
            )
        }

        grouped = create_grouped_statistics(
            combined
        )

        generate_visualizations(
            train,
            validation,
            grouped,
            drift,
            outliers
        )

        if calculate_sha256(
            MODEL_READY_DATASET_PATH
        ) != source_hash:

            raise ValueError(
                "Source dataset changed during analysis."
            )

        save_reports(
            numerical_stats,
            categorical_stats,
            outliers,
            drift,
            grouped,
            operational_stats,
            source_hash
        )

        print("\n" + "=" * 95)

        print(
            "FOODBRIDGE AI - FINAL STATISTICAL ANALYSIS"
        )

        print("=" * 95)

        print("\nTARGET DISTRIBUTION")

        print(
            numerical_stats.loc[
                numerical_stats["feature"].eq(
                    TARGET_COLUMN
                )
            ].round(4).to_string(index=False)
        )

        print("\nNUMERICAL FEATURE STATISTICS")

        print(
            numerical_stats.loc[
                numerical_stats["split"].eq("train"),
                [
                    "feature",
                    "mean",
                    "median",
                    "std",
                    "minimum",
                    "maximum",
                    "skewness"
                ]
            ].round(4).to_string(index=False)
        )

        print("\nOUTLIER ANALYSIS")

        print(
            outliers[
                [
                    "split",
                    "feature",
                    "total_outliers",
                    "outlier_percentage"
                ]
            ].round(4).to_string(index=False)
        )

        print("\nDISTRIBUTION DRIFT")

        print(
            drift[
                [
                    "feature",
                    "psi",
                    "ks_statistic",
                    "status"
                ]
            ].round(6).to_string(index=False)
        )

        print("\nOPERATIONAL STATISTICS")

        print(
            json.dumps(
                operational_stats,
                indent=4,
                allow_nan=False
            )
        )

        print("\n" + "=" * 95)

        print("Training records:", len(train))

        print(
            "Validation records:",
            len(validation)
        )

        print(
            "Total analyzed records:",
            len(combined)
        )

        print("Numerical columns:", len(NUMERICAL_COLUMNS))

        print(
            "Categorical features:",
            len(MODEL_CATEGORICAL_FEATURES)
        )

        print("Figures generated: 12")

        print("Outliers removed: False")

        print("Test statistics calculated: False")

        print("Source dataset unchanged: True")

        print("Overall status: COMPLETED")

        print("=" * 95)

        return 0

    except Exception:

        logger.exception(
            "Final statistical analysis failed."
        )

        return 1


if __name__ == "__main__":

    sys.exit(main())