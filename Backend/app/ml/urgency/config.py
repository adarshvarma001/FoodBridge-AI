"""Configuration for FoodBridge AI urgency inference."""

from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[3]

MODEL_PATH = BACKEND_ROOT / "ml_artifacts" / "urgency" / "foodbridge_urgency_model.pkl"

MODEL_NAME = "FoodBridge AI Urgency Prediction"
MODEL_VERSION = "foodbridge_urgency_v1_scaled"

EXPECTED_MODEL_SHA256 = (
    "e21eb1b4e16dae10232e7059761e4406c8e3757d925571394ceb93184511e3d3"
)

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

ELIGIBILITY_CONFIG = {
    "minimum_remaining_hours": 0.5,
    "delivery_buffer_hours": 0.5,
}

REFERENCE_TEST_ACCURACY = 0.9090
REFERENCE_CV_ACCURACY = 0.8992
