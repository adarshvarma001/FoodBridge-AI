"""Standalone training pipeline for FoodBridge AI urgency model."""

import hashlib
import json
import logging
import sys

import joblib
import numpy as np
import pandas as pd
import sklearn

from sklearn.compose import ColumnTransformer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix,
    precision_score,
    recall_score,
    f1_score,
)
from sklearn.model_selection import (
    train_test_split,
    StratifiedKFold,
    cross_validate,
)
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import (
    LabelEncoder,
    OneHotEncoder,
    StandardScaler,
)

from src.config import (
    DATASET_PATH,
    MODEL_PATH,
    TRAINED_MODEL_PATH,
    METRICS_PATH,
    MODEL_DIR,
    RESULTS_DIR,
    MODEL_NAME,
    MODEL_VERSION,
    TARGET_COLUMN,
    TARGET_CLASSES,
    FEATURES,
    CATEGORICAL_FEATURES,
    NUMERICAL_FEATURES,
    RANDOM_STATE,
    TEST_SIZE,
    CV_FOLDS,
    MODEL_PARAMS,
    REFERENCE_TEST_ACCURACY,
    EXPECTED_MODEL_SHA256,
)


# ============================================================
# LOGGING CONFIGURATION
# ============================================================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)

logger = logging.getLogger(__name__)


# ============================================================
# DATASET LOADING
# ============================================================

def load_dataset():
    """Load and validate the training dataset."""

    if not DATASET_PATH.is_file():
        raise FileNotFoundError(
            f"Dataset not found: {DATASET_PATH}"
        )

    df = pd.read_csv(DATASET_PATH)

    required_columns = FEATURES + [TARGET_COLUMN]

    missing_columns = [
        column
        for column in required_columns
        if column not in df.columns
    ]

    if missing_columns:
        raise ValueError(
            f"Missing dataset columns: {missing_columns}"
        )

    if df.empty:
        raise ValueError("Dataset is empty.")

    if df[required_columns].isnull().any().any():
        raise ValueError(
            "Missing values detected in required columns."
        )

    if not np.isfinite(
        df[NUMERICAL_FEATURES].to_numpy(dtype=float)
    ).all():
        raise ValueError(
            "Non-finite numerical values detected."
        )

    actual_classes = sorted(
        df[TARGET_COLUMN].unique().tolist()
    )

    if actual_classes != sorted(TARGET_CLASSES):
        raise ValueError(
            f"Unexpected target classes: {actual_classes}"
        )

    logger.info("Dataset loaded successfully.")
    logger.info("Dataset shape: %s", df.shape)
    logger.info("Duplicate rows: %d", df.duplicated().sum())

    return df


# ============================================================
# DATA PREPARATION
# ============================================================

def prepare_data(df):
    """Prepare features, encode labels and split dataset."""

    X = df[FEATURES].copy()
    y = df[TARGET_COLUMN].copy()

    label_encoder = LabelEncoder()
    y_encoded = label_encoder.fit_transform(y)

    X_train, X_test, y_train, y_test = train_test_split(
        X,
        y_encoded,
        test_size=TEST_SIZE,
        random_state=RANDOM_STATE,
        stratify=y_encoded,
    )

    logger.info("Training records: %d", len(X_train))
    logger.info("Testing records: %d", len(X_test))
    logger.info("Classes: %s", label_encoder.classes_)

    return (
        X_train,
        X_test,
        y_train,
        y_test,
        label_encoder,
    )


# ============================================================
# MODEL PIPELINE
# ============================================================

def build_pipeline():
    """Build preprocessing and classification pipeline."""

    preprocessor = ColumnTransformer(
        transformers=[
            (
                "categorical",
                OneHotEncoder(handle_unknown="ignore"),
                CATEGORICAL_FEATURES,
            ),
            (
                "numerical",
                StandardScaler(),
                NUMERICAL_FEATURES,
            ),
        ]
    )

    classifier = LogisticRegression(**MODEL_PARAMS)

    pipeline = Pipeline(
        steps=[
            ("preprocessor", preprocessor),
            ("model", classifier),
        ]
    )

    logger.info("Model pipeline initialized.")

    return pipeline


# ============================================================
# MODEL TRAINING
# ============================================================

def train_model(pipeline, X_train, y_train):
    """Train the Logistic Regression pipeline."""

    logger.info("Starting model training.")

    pipeline.fit(X_train, y_train)

    logger.info("Model training completed.")

    classifier = pipeline.named_steps["model"]

    logger.info(
        "Iterations used: %s",
        classifier.n_iter_,
    )

    return pipeline


# ============================================================
# MODEL EVALUATION
# ============================================================

def evaluate_model(
    pipeline,
    X_test,
    y_test,
    label_encoder,
):
    """Evaluate model on the independent test partition."""

    predictions = pipeline.predict(X_test)

    actual_labels = label_encoder.inverse_transform(y_test)

    predicted_labels = label_encoder.inverse_transform(
        predictions
    )

    critical_errors = int(
        np.sum(
            (actual_labels == "HIGH")
            & (predicted_labels == "LOW")
        )
    )

    metrics = {
        "accuracy": float(
            accuracy_score(y_test, predictions)
        ),
        "weighted_precision": float(
            precision_score(
                y_test,
                predictions,
                average="weighted",
                zero_division=0,
            )
        ),
        "weighted_recall": float(
            recall_score(
                y_test,
                predictions,
                average="weighted",
                zero_division=0,
            )
        ),
        "weighted_f1": float(
            f1_score(
                y_test,
                predictions,
                average="weighted",
                zero_division=0,
            )
        ),
        "macro_f1": float(
            f1_score(
                y_test,
                predictions,
                average="macro",
                zero_division=0,
            )
        ),
        "critical_high_to_low_errors": critical_errors,
        "test_records": len(X_test),
        "confusion_matrix": confusion_matrix(
            y_test,
            predictions,
        ).tolist(),
        "class_order": label_encoder.classes_.tolist(),
    }

    print("\n" + "=" * 60)
    print("MODEL EVALUATION REPORT")
    print("=" * 60)

    for metric in [
        "accuracy",
        "weighted_precision",
        "weighted_recall",
        "weighted_f1",
        "macro_f1",
    ]:
        print(
            f"{metric:25s}: "
            f"{metrics[metric] * 100:.2f}%"
        )

    print("Critical HIGH-to-LOW errors:", critical_errors)

    print("\nCLASSIFICATION REPORT")

    print(
        classification_report(
            y_test,
            predictions,
            target_names=label_encoder.classes_,
            zero_division=0,
        )
    )

    print("CONFUSION MATRIX")

    print(
        np.array(metrics["confusion_matrix"])
    )

    return metrics


# ============================================================
# CROSS-VALIDATION
# ============================================================

def perform_cross_validation(
    pipeline,
    X_train,
    y_train,
):
    """Perform stratified cross-validation on training data."""

    logger.info("Starting %d-fold cross-validation.", CV_FOLDS)

    cv = StratifiedKFold(
        n_splits=CV_FOLDS,
        shuffle=True,
        random_state=RANDOM_STATE,
    )

    scoring = {
        "accuracy": "accuracy",
        "precision": "precision_weighted",
        "recall": "recall_weighted",
        "weighted_f1": "f1_weighted",
        "macro_f1": "f1_macro",
    }

    scores = cross_validate(
        pipeline,
        X_train,
        y_train,
        cv=cv,
        scoring=scoring,
        n_jobs=-1,
        error_score="raise",
    )

    results = {}

    print("\n" + "=" * 60)
    print("CROSS-VALIDATION REPORT")
    print("=" * 60)

    for metric in scoring:

        values = scores[f"test_{metric}"]

        results[metric] = {
            "mean": float(values.mean()),
            "std": float(values.std()),
            "fold_scores": values.tolist(),
        }

        print(
            f"{metric:20s}: "
            f"{values.mean():.4f} "
            f"+/- {values.std():.4f}"
        )

    return results


# ============================================================
# ORIGINAL MODEL COMPARISON
# ============================================================

def compare_original_model(
    pipeline,
    X_test,
    y_test,
    label_encoder,
):
    """Compare independently trained and original models."""

    if not MODEL_PATH.is_file():
        raise FileNotFoundError(
            f"Original model not found: {MODEL_PATH}"
        )

    original_hash = hashlib.sha256(
        MODEL_PATH.read_bytes()
    ).hexdigest()

    if original_hash != EXPECTED_MODEL_SHA256:
        raise ValueError(
            "Original model checksum mismatch."
        )

    original_package = joblib.load(MODEL_PATH)

    original_pipeline = original_package["model"]

    if list(original_package["features"]) != FEATURES:
        raise ValueError("Original feature order mismatch.")

    if not np.array_equal(
        original_package["label_encoder"].classes_,
        label_encoder.classes_,
    ):
        raise ValueError("Original target class mismatch.")

    original_predictions = original_pipeline.predict(X_test)
    new_predictions = pipeline.predict(X_test)

    original_probabilities = original_pipeline.predict_proba(
        X_test
    )

    new_probabilities = pipeline.predict_proba(X_test)

    original_accuracy = accuracy_score(
        y_test,
        original_predictions,
    )

    new_accuracy = accuracy_score(
        y_test,
        new_predictions,
    )

    comparison = {
        "original_checksum_verified": True,
        "original_accuracy": float(original_accuracy),
        "retrained_accuracy": float(new_accuracy),
        "reference_accuracy": REFERENCE_TEST_ACCURACY,
        "prediction_agreement": float(
            np.mean(original_predictions == new_predictions)
        ),
        "exact_prediction_match": bool(
            np.array_equal(
                original_predictions,
                new_predictions,
            )
        ),
        "probability_match": bool(
            np.allclose(
                original_probabilities,
                new_probabilities,
            )
        ),
        "maximum_probability_difference": float(
            np.max(
                np.abs(
                    original_probabilities
                    - new_probabilities
                )
            )
        ),
    }

    print("\n" + "=" * 60)
    print("ORIGINAL MODEL COMPARISON")
    print("=" * 60)

    for key, value in comparison.items():
        print(f"{key}: {value}")

    return comparison


# ============================================================
# MODEL SERIALIZATION
# ============================================================

def save_model(pipeline, label_encoder):
    """Save retrained model without replacing original model."""

    MODEL_DIR.mkdir(parents=True, exist_ok=True)

    package = {
        "model": pipeline,
        "label_encoder": label_encoder,
        "features": FEATURES,
        "version": MODEL_VERSION,
    }

    joblib.dump(package, TRAINED_MODEL_PATH)

    checksum = hashlib.sha256(
        TRAINED_MODEL_PATH.read_bytes()
    ).hexdigest()

    logger.info(
        "Retrained model saved: %s",
        TRAINED_MODEL_PATH,
    )

    logger.info("Retrained model SHA-256: %s", checksum)

    return checksum


# ============================================================
# METRICS SERIALIZATION
# ============================================================

def save_metrics(
    evaluation,
    cross_validation,
    comparison,
    checksum,
):
    """Save training results as a structured JSON report."""

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)

    report = {
        "model_name": MODEL_NAME,
        "model_version": MODEL_VERSION,
        "model_parameters": MODEL_PARAMS,
        "random_state": RANDOM_STATE,
        "test_size": TEST_SIZE,
        "features": FEATURES,
        "evaluation": evaluation,
        "cross_validation": cross_validation,
        "original_model_comparison": comparison,
        "retrained_model_sha256": checksum,
        "environment": {
            "python": sys.version,
            "scikit_learn": sklearn.__version__,
            "pandas": pd.__version__,
            "numpy": np.__version__,
            "joblib": joblib.__version__,
        },
    }

    with METRICS_PATH.open(
        "w",
        encoding="utf-8",
    ) as file:

        json.dump(report, file, indent=4)

    logger.info("Metrics saved: %s", METRICS_PATH)


# ============================================================
# MAIN EXECUTION
# ============================================================

def main():
    """Execute the complete standalone training workflow."""

    logger.info("Starting FoodBridge AI training pipeline.")

    df = load_dataset()

    (
        X_train,
        X_test,
        y_train,
        y_test,
        label_encoder,
    ) = prepare_data(df)

    pipeline = build_pipeline()

    pipeline = train_model(
        pipeline,
        X_train,
        y_train,
    )

    evaluation = evaluate_model(
        pipeline,
        X_test,
        y_test,
        label_encoder,
    )

    cross_validation = perform_cross_validation(
        pipeline,
        X_train,
        y_train,
    )

    comparison = compare_original_model(
        pipeline,
        X_test,
        y_test,
        label_encoder,
    )

    checksum = save_model(
        pipeline,
        label_encoder,
    )

    save_metrics(
        evaluation,
        cross_validation,
        comparison,
        checksum,
    )

    logger.info("Standalone training completed successfully.")

    print("\n" + "=" * 60)
    print("TRAINING PIPELINE COMPLETED")
    print("=" * 60)

    print("Original model preserved:", MODEL_PATH)
    print("Retrained model:", TRAINED_MODEL_PATH)
    print("Training metrics:", METRICS_PATH)


if __name__ == "__main__":

    try:
        main()

    except Exception:

        logger.exception("Training pipeline failed.")

        sys.exit(1)