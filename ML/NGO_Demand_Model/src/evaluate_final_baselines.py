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

from sklearn.metrics import (
    mean_absolute_error,
    mean_squared_error,
    r2_score
)

from src.config import (
    GENERATED_DEMAND_PATH,
    MODEL_READY_DATASET_PATH,
    FINAL_LEAKAGE_REPORT_PATH,
    FINAL_STATISTICAL_REPORT_PATH,
    FINAL_BASELINE_EVALUATION_REPORT_PATH,
    FINAL_BASELINE_METRICS_PATH,
    FINAL_BASELINE_PREDICTIONS_PATH,
    FINAL_BASELINE_NGO_METRICS_PATH,
    FINAL_BASELINE_CITY_METRICS_PATH,
    FINAL_BASELINE_MONTHLY_METRICS_PATH,
    FINAL_BASELINE_FIGURES_DIR,
    BASELINE_PRIMARY_METRIC,
    BASELINE_EVALUATION_SPLIT,
    SEASONAL_LAG_DAYS,
    SPLIT_DATE_RANGES,
    EXPECTED_SPLIT_RECORDS,
    TARGET_COLUMN,
    FORECAST_PROTOCOL,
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


BASELINE_NAMES = [
    "Global Mean",
    "NGO Historical Mean",
    "Previous Day",
    "Previous Week Average",
    "Previous Month Average",
    "Seasonal Naive"
]


# ==========================================
# LOAD REPORTS
# ==========================================

def load_report(path):

    with open(path, "r", encoding="utf-8") as file:

        return json.load(file)


# ==========================================
# LOAD AND VERIFY DATASETS
# ==========================================

def load_datasets():

    leakage_report = load_report(
        FINAL_LEAKAGE_REPORT_PATH
    )

    statistical_report = load_report(
        FINAL_STATISTICAL_REPORT_PATH
    )

    if leakage_report["overall_status"] != "PASSED":

        raise ValueError(
            "Final leakage audit must pass."
        )

    if statistical_report["overall_status"] != "COMPLETED":

        raise ValueError(
            "Statistical analysis must be completed."
        )

    source_paths = {
        "historical": GENERATED_DEMAND_PATH,
        "model_ready": MODEL_READY_DATASET_PATH
    }

    source_hashes = {
        name: calculate_sha256(path)
        for name, path in source_paths.items()
    }

    if source_hashes != leakage_report["source_checksums"]:

        raise ValueError(
            "Dataset checksums changed after leakage audit."
        )

    if (
        source_hashes["model_ready"]
        != statistical_report["source_sha256"]
    ):

        raise ValueError(
            "Dataset changed after statistical analysis."
        )

    validation_end = pd.Timestamp(
        SPLIT_DATE_RANGES["validation"]["end"]
    )

    historical = pd.read_csv(
        GENERATED_DEMAND_PATH,
        usecols=["ngo_id", "date", TARGET_COLUMN],
        parse_dates=["date"]
    )

    historical = historical.loc[
        historical["date"].le(validation_end)
    ].copy()

    model_ready = pd.read_csv(
        MODEL_READY_DATASET_PATH,
        parse_dates=["date"]
    )

    splits = {}

    for name in ["train", "validation"]:

        date_range = SPLIT_DATE_RANGES[name]

        df = model_ready.loc[
            model_ready["date"].between(
                pd.Timestamp(date_range["start"]),
                pd.Timestamp(date_range["end"])
            )
        ].copy()

        df = df.sort_values(
            ["ngo_id", "date"]
        ).reset_index(drop=True)

        if len(df) != EXPECTED_SPLIT_RECORDS[name]:

            raise ValueError(
                f"Unexpected split size: {name}"
            )

        splits[name] = df

        logger.info(
            "%s dataset loaded: %s",
            name,
            df.shape
        )

    return (
        historical,
        splits["train"],
        splits["validation"],
        source_hashes
    )


# ==========================================
# GENERATE BASELINE PREDICTIONS
# ==========================================

def generate_predictions(
    historical,
    train,
    validation
):

    predictions = validation[
        [
            "ngo_id",
            "date",
            "city",
            TARGET_COLUMN
        ]
    ].copy()

    # 1. Global mean fitted on training only

    global_mean = float(
        train[TARGET_COLUMN].mean()
    )

    predictions["Global Mean"] = global_mean

    # 2. NGO-specific mean fitted on training only

    ngo_means = train.groupby(
        "ngo_id"
    )[TARGET_COLUMN].mean()

    predictions["NGO Historical Mean"] = (
        validation["ngo_id"]
        .map(ngo_means)
        .fillna(global_mean)
    )

    # 3. Previous-day demand

    predictions["Previous Day"] = (
        validation["previous_day_demand"]
    )

    # 4. Previous-week average

    predictions["Previous Week Average"] = (
        validation["previous_week_avg_demand"]
    )

    # 5. Previous-month average

    predictions["Previous Month Average"] = (
        validation["previous_month_avg_demand"]
    )

    # 6. Seasonal naive: exact date seven days earlier

    seasonal_history = historical.rename(
        columns={
            "date": "source_date",
            TARGET_COLUMN: "Seasonal Naive"
        }
    ).copy()

    seasonal_history["date"] = (
        seasonal_history["source_date"]
        + pd.Timedelta(days=SEASONAL_LAG_DAYS)
    )

    predictions = predictions.merge(
        seasonal_history[
            [
                "ngo_id",
                "date",
                "source_date",
                "Seasonal Naive"
            ]
        ],
        on=["ngo_id", "date"],
        how="left",
        validate="one_to_one"
    )

    if predictions["source_date"].isna().any():

        raise ValueError(
            "Seasonal history is incomplete."
        )

    lag = (
        predictions["date"]
        - predictions["source_date"]
    ).dt.days

    if not lag.eq(SEASONAL_LAG_DAYS).all():

        raise ValueError(
            "Seasonal lag alignment failed."
        )

    predictions = predictions.drop(
        columns=["source_date"]
    )

    if predictions[BASELINE_NAMES].isna().any().any():

        raise ValueError(
            "Missing baseline predictions."
        )

    values = predictions[
        BASELINE_NAMES
    ].to_numpy(dtype=float)

    if not np.isfinite(values).all():

        raise ValueError(
            "Non-finite baseline predictions."
        )

    if (values < 0).any():

        raise ValueError(
            "Negative baseline predictions."
        )

    if len(predictions) != len(validation):

        raise ValueError(
            "Prediction record count mismatch."
        )

    if predictions.duplicated(
        ["ngo_id", "date"]
    ).any():

        raise ValueError(
            "Duplicate prediction keys."
        )

    return predictions


# ==========================================
# CALCULATE EVALUATION METRICS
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

    errors = predicted - actual

    absolute_errors = np.abs(errors)

    total_actual = np.abs(actual).sum()

    wape = (
        absolute_errors.sum()
        / total_actual
        * 100
        if total_actual > 0
        else None
    )

    return {
        "records": int(len(actual)),

        "mae": float(
            mean_absolute_error(
                actual,
                predicted
            )
        ),

        "rmse": float(
            np.sqrt(
                mean_squared_error(
                    actual,
                    predicted
                )
            )
        ),

        "r2": (
            float(r2_score(actual, predicted))
            if len(actual) > 1
            and np.ptp(actual) > 0
            else None
        ),

        "wape": (
            float(wape)
            if wape is not None
            else None
        ),

        "bias": float(errors.mean()),

        "underprediction_rate": float(
            np.mean(errors < 0) * 100
        ),

        "overprediction_rate": float(
            np.mean(errors > 0) * 100
        ),

        "exact_prediction_rate": float(
            np.mean(errors == 0) * 100
        ),

        "mean_underprediction": (
            float(-errors[errors < 0].mean())
            if np.any(errors < 0)
            else 0.0
        ),

        "mean_overprediction": (
            float(errors[errors > 0].mean())
            if np.any(errors > 0)
            else 0.0
        ),

        "p90_absolute_error": float(
            np.percentile(
                absolute_errors,
                90
            )
        ),

        "p95_absolute_error": float(
            np.percentile(
                absolute_errors,
                95
            )
        )
    }


# ==========================================
# EVALUATE ALL BASELINES
# ==========================================

def evaluate_baselines(predictions):

    records = []

    actual = predictions[TARGET_COLUMN]

    for baseline in BASELINE_NAMES:

        metrics = calculate_metrics(
            actual,
            predictions[baseline]
        )

        records.append({
            "baseline": baseline,
            **metrics
        })

    results = pd.DataFrame(records)

    results = results.sort_values(
        [BASELINE_PRIMARY_METRIC, "rmse"]
    ).reset_index(drop=True)

    results.insert(
        0,
        "rank",
        np.arange(1, len(results) + 1)
    )

    global_mae = results.loc[
        results["baseline"].eq("Global Mean"),
        "mae"
    ].iloc[0]

    results["mae_improvement_vs_global_pct"] = (
        (global_mae - results["mae"])
        / global_mae
        * 100
        if global_mae > 0
        else 0.0
    )

    return results


# ==========================================
# GROUPED PERFORMANCE EVALUATION
# ==========================================

def evaluate_grouped_baselines(
    predictions,
    group_column
):

    records = []

    for group, df in predictions.groupby(
        group_column
    ):

        for baseline in BASELINE_NAMES:

            metrics = calculate_metrics(
                df[TARGET_COLUMN],
                df[baseline]
            )

            records.append({
                group_column: str(group),
                "baseline": baseline,
                **metrics
            })

    return pd.DataFrame(records)


# ==========================================
# FIGURE HELPER
# ==========================================

def save_figure(filename):

    plt.tight_layout()

    plt.savefig(
        FINAL_BASELINE_FIGURES_DIR / filename,
        dpi=200,
        bbox_inches="tight"
    )

    plt.close()

    logger.info(
        "Figure saved: %s",
        filename
    )


# ==========================================
# GENERATE VISUALIZATIONS
# ==========================================

def generate_visualizations(
    metrics,
    predictions,
    monthly_metrics
):

    FINAL_BASELINE_FIGURES_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    # 1. MAE comparison

    plt.figure(figsize=(11, 6))

    sns.barplot(
        data=metrics,
        x="mae",
        y="baseline"
    )

    plt.title("Baseline Forecasting - MAE")
    plt.xlabel("Mean absolute error in meals")

    save_figure("01_baseline_mae.png")

    # 2. RMSE comparison

    plt.figure(figsize=(11, 6))

    sns.barplot(
        data=metrics.sort_values("rmse"),
        x="rmse",
        y="baseline"
    )

    plt.title("Baseline Forecasting - RMSE")

    save_figure("02_baseline_rmse.png")

    # 3. WAPE comparison

    plt.figure(figsize=(11, 6))

    sns.barplot(
        data=metrics.sort_values("wape"),
        x="wape",
        y="baseline"
    )

    plt.title("Baseline Forecasting - WAPE")
    plt.xlabel("Weighted absolute percentage error")

    save_figure("03_baseline_wape.png")

    # 4. Prediction bias

    plt.figure(figsize=(11, 6))

    sns.barplot(
        data=metrics,
        x="bias",
        y="baseline"
    )

    plt.axvline(
        0,
        linestyle="--"
    )

    plt.title("Baseline Prediction Bias")
    plt.xlabel("Predicted minus actual demand")

    save_figure("04_baseline_bias.png")

    # 5. Actual versus best baseline

    best_baseline = metrics.iloc[0]["baseline"]

    sample = predictions.sample(
        n=min(5000, len(predictions)),
        random_state=42
    )

    plt.figure(figsize=(9, 8))

    sns.scatterplot(
        data=sample,
        x=TARGET_COLUMN,
        y=best_baseline,
        alpha=0.3
    )

    maximum = max(
        sample[TARGET_COLUMN].max(),
        sample[best_baseline].max()
    )

    plt.plot(
        [0, maximum],
        [0, maximum],
        linestyle="--"
    )

    plt.title(
        f"Actual versus Predicted: {best_baseline}"
    )

    save_figure("05_actual_vs_predicted.png")

    # 6. Best baseline error distribution

    errors = (
        predictions[best_baseline]
        - predictions[TARGET_COLUMN]
    )

    plt.figure(figsize=(11, 6))

    sns.histplot(
        errors,
        bins=60,
        kde=True
    )

    plt.axvline(
        0,
        linestyle="--"
    )

    plt.title(
        f"Prediction Error Distribution: {best_baseline}"
    )

    save_figure("06_error_distribution.png")

    # 7. Monthly baseline performance

    plt.figure(figsize=(13, 7))

    sns.lineplot(
        data=monthly_metrics,
        x="month_period",
        y="mae",
        hue="baseline",
        marker="o"
    )

    plt.title("Monthly Baseline MAE")
    plt.xticks(rotation=30)

    save_figure("07_monthly_baseline_mae.png")


# ==========================================
# SAVE REPORTS
# ==========================================

def save_reports(
    metrics,
    predictions,
    ngo_metrics,
    city_metrics,
    monthly_metrics,
    source_hashes
):

    REPORTS_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    metrics.to_csv(
        FINAL_BASELINE_METRICS_PATH,
        index=False
    )

    predictions.to_csv(
        FINAL_BASELINE_PREDICTIONS_PATH,
        index=False
    )

    ngo_metrics.to_csv(
        FINAL_BASELINE_NGO_METRICS_PATH,
        index=False
    )

    city_metrics.to_csv(
        FINAL_BASELINE_CITY_METRICS_PATH,
        index=False
    )

    monthly_metrics.to_csv(
        FINAL_BASELINE_MONTHLY_METRICS_PATH,
        index=False
    )

    best = metrics.iloc[0]

    report = {
        "project": "FoodBridge AI",

        "module": "NGO Demand Prediction",

        "stage": "Final Baseline Evaluation",

        "generated_at": datetime.now(
            timezone.utc
        ).isoformat(),

        "dataset_type": "SYNTHETIC",

        "forecast_protocol": FORECAST_PROTOCOL,

        "evaluation_split":
            BASELINE_EVALUATION_SPLIT,

        "source_checksums": source_hashes,

        "training_records":
            EXPECTED_SPLIT_RECORDS["train"],

        "validation_records":
            int(len(predictions)),

        "baseline_count":
            len(BASELINE_NAMES),

        "baseline_names":
            BASELINE_NAMES,

        "primary_metric":
            BASELINE_PRIMARY_METRIC,

        "best_baseline":
            str(best["baseline"]),

        "benchmark_mae":
            float(best["mae"]),

        "benchmark_rmse":
            float(best["rmse"]),

        "benchmark_r2":
            float(best["r2"]),

        "benchmark_wape":
            float(best["wape"]),

        "benchmark_bias":
            float(best["bias"]),

        "baseline_results":
            metrics.to_dict(orient="records"),

        "seasonal_lag_days":
            SEASONAL_LAG_DAYS,

        "test_metrics_calculated": False,

        "ml_model_trained": False,

        "figures_generated": 7,

        "overall_status": "COMPLETED"
    }

    with open(
        FINAL_BASELINE_EVALUATION_REPORT_PATH,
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
        "Baseline evaluation report saved: %s",
        FINAL_BASELINE_EVALUATION_REPORT_PATH
    )


# ==========================================
# MAIN EXECUTION
# ==========================================

def main():

    try:

        logger.info(
            "Starting final baseline evaluation"
        )

        (
            historical,
            train,
            validation,
            source_hashes
        ) = load_datasets()

        predictions = generate_predictions(
            historical,
            train,
            validation
        )

        metrics = evaluate_baselines(
            predictions
        )

        ngo_metrics = evaluate_grouped_baselines(
            predictions,
            "ngo_id"
        )

        city_metrics = evaluate_grouped_baselines(
            predictions,
            "city"
        )

        monthly_predictions = predictions.copy()

        monthly_predictions["month_period"] = (
            monthly_predictions["date"]
            .dt.to_period("M")
            .astype(str)
        )

        monthly_metrics = evaluate_grouped_baselines(
            monthly_predictions,
            "month_period"
        )

        generate_visualizations(
            metrics,
            predictions,
            monthly_metrics
        )

        for name, path in {
            "historical": GENERATED_DEMAND_PATH,
            "model_ready": MODEL_READY_DATASET_PATH
        }.items():

            if (
                calculate_sha256(path)
                != source_hashes[name]
            ):

                raise ValueError(
                    f"Source dataset changed: {name}"
                )

        save_reports(
            metrics,
            predictions,
            ngo_metrics,
            city_metrics,
            monthly_metrics,
            source_hashes
        )

        print("\n" + "=" * 100)

        print(
            "FOODBRIDGE AI - FINAL BASELINE EVALUATION"
        )

        print("=" * 100)

        print("\nBASELINE PERFORMANCE RANKING")

        print(
            metrics[
                [
                    "rank",
                    "baseline",
                    "mae",
                    "rmse",
                    "r2",
                    "wape",
                    "bias"
                ]
            ].round(6).to_string(index=False)
        )

        print("\nPREDICTION ERROR ANALYSIS")

        print(
            metrics[
                [
                    "baseline",
                    "underprediction_rate",
                    "overprediction_rate",
                    "mean_underprediction",
                    "p90_absolute_error",
                    "p95_absolute_error"
                ]
            ].round(4).to_string(index=False)
        )

        print("\nBASELINE IMPROVEMENT")

        print(
            metrics[
                [
                    "baseline",
                    "mae_improvement_vs_global_pct"
                ]
            ].round(4).to_string(index=False)
        )

        best = metrics.iloc[0]

        print("\n" + "=" * 100)

        print("BEST BASELINE:", best["baseline"])

        print("Benchmark MAE:", round(best["mae"], 6))

        print("Benchmark RMSE:", round(best["rmse"], 6))

        print("Benchmark R2:", round(best["r2"], 6))

        print("Benchmark WAPE:", round(best["wape"], 6))

        print("Benchmark bias:", round(best["bias"], 6))

        print("\nTraining records:", len(train))

        print("Validation records:", len(validation))

        print("Baseline models:", len(BASELINE_NAMES))

        print(
            "Total baseline predictions:",
            len(predictions) * len(BASELINE_NAMES)
        )

        print("NGO metric records:", len(ngo_metrics))

        print("City metric records:", len(city_metrics))

        print(
            "Monthly metric records:",
            len(monthly_metrics)
        )

        print("Figures generated: 7")

        print("Test metrics calculated: False")

        print("ML model trained: False")

        print("Source datasets unchanged: True")

        print("Overall status: COMPLETED")

        print("=" * 100)

        return 0

    except Exception:

        logger.exception(
            "Final baseline evaluation failed."
        )

        return 1


if __name__ == "__main__":

    sys.exit(main())
    