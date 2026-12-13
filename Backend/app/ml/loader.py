"""Reusable model loading for FoodBridge AI."""

from functools import lru_cache
from pathlib import Path
from threading import Lock

BACKEND_ROOT = Path(__file__).resolve().parents[2]

NGO_PACKAGE_ROOT = (
    BACKEND_ROOT / "ml_artifacts" / "ngo_demand" / "foodbridge_ngo_demand_v1"
)

_model_lock = Lock()


@lru_cache(maxsize=1)
def _load_urgency_predictor():
    from app.ml.urgency.predict import UrgencyPredictor

    return UrgencyPredictor()


@lru_cache(maxsize=1)
def _load_ngo_demand_predictor():
    from ml_artifacts.ngo_demand.foodbridge_ngo_demand_v1.src.predict import (
        NGODemandPredictor,
    )

    return NGODemandPredictor(package_root=NGO_PACKAGE_ROOT)


def get_urgency_predictor():
    """Return the cached urgency predictor."""

    with _model_lock:
        return _load_urgency_predictor()


def get_ngo_demand_predictor():
    """Return the cached NGO demand predictor."""

    with _model_lock:
        return _load_ngo_demand_predictor()
