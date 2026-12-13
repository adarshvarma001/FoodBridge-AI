"""Centralized configuration for FoodBridge AI urgency model."""

from pathlib import Path


# ============================================================
# PROJECT PATHS
# ============================================================

PROJECT_ROOT = Path(__file__).resolve().parents[1]

DATASET_DIR = PROJECT_ROOT / "datasets"
MODEL_DIR = PROJECT_ROOT / "models"
RESULTS_DIR = PROJECT_ROOT / "results"

DATASET_PATH = DATASET_DIR / "foodbridge_urgency_dataset.csv"

# Preserve the original verified model
MODEL_PATH = MODEL_DIR / "foodbridge_urgency_model.pkl"

# Save independently trained model separately
TRAINED_MODEL_PATH = MODEL_DIR / "foodbridge_urgency_retrained.pkl"

METRICS_PATH = RESULTS_DIR / "training_metrics.json"


# ============================================================
# MODEL METADATA
# ============================================================

MODEL_NAME = "FoodBridge AI Urgency Prediction"

MODEL_VERSION = "foodbridge_urgency_v1_scaled"

TARGET_COLUMN = "urgency_level"

EXPECTED_MODEL_SHA256 = (
    "e21eb1b4e16dae10232e7059761e4406c"
    "8e3757d925571394ceb93184511e3d3"
)


# ============================================================
# INPUT FEATURES
# ============================================================

FEATURES = [
    "food_type",
    "food_category",
    "quantity_kg",
    "meal_count",
    "food_age_hours",
    "storage_condition",
    "remaining_usable_hours",
    "pickup_deadline_hours",
    "packaging_type",
    "preparation_hour",
]

CATEGORICAL_FEATURES = [
    "food_type",
    "food_category",
    "storage_condition",
    "packaging_type",
]

NUMERICAL_FEATURES = [
    "quantity_kg",
    "meal_count",
    "food_age_hours",
    "remaining_usable_hours",
    "pickup_deadline_hours",
    "preparation_hour",
]

TARGET_CLASSES = [
    "HIGH",
    "LOW",
    "MEDIUM",
]


# ============================================================
# TRAINING CONFIGURATION
# ============================================================

RANDOM_STATE = 42
TEST_SIZE = 0.20
CV_FOLDS = 5

MODEL_PARAMS = {
    "solver": "lbfgs",
    "max_iter": 3000,
    "C": 1.0,
    "random_state": RANDOM_STATE,
}


# ============================================================
# ELIGIBILITY CONFIGURATION
# ============================================================

ELIGIBILITY_CONFIG = {
    "minimum_remaining_hours": 0.5,
    "delivery_buffer_hours": 0.5,
}


# ============================================================
# REFERENCE PERFORMANCE
# ============================================================

REFERENCE_TEST_ACCURACY = 0.9090
REFERENCE_CV_ACCURACY = 0.8992