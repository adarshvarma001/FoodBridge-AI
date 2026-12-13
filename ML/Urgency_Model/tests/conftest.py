"""Shared Pytest fixtures for FoodBridge AI."""

import pytest

from src.predict import UrgencyPredictor


@pytest.fixture(scope="session")
def predictor():
    """Load the verified model once per test session."""

    return UrgencyPredictor()


@pytest.fixture(scope="session")
def allowed_categories(predictor):
    """Return supported categorical input values."""

    return predictor.allowed_categories


@pytest.fixture
def valid_input():
    """Return a fresh valid donation input for each test."""

    return {
        "food_type": "mixed_meal",
        "food_category": "non_vegetarian",
        "quantity_kg": 18.67,
        "meal_count": 71,
        "food_age_hours": 1.64,
        "storage_condition": "refrigerated",
        "remaining_usable_hours": 10.36,
        "pickup_deadline_hours": 6.86,
        "packaging_type": "sealed",
        "preparation_hour": 19,
    }