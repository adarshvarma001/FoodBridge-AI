import sys
import json
import hashlib

from pathlib import Path

import numpy as np
import pandas as pd
import joblib

from threadpoolctl import threadpool_limits

from .validation import validate_input
from .allocation import calculate_allocation


PACKAGE_ROOT = Path(__file__).resolve().parents[1]


def calculate_sha256(path):

    sha256 = hashlib.sha256()

    with open(path, "rb") as file:

        for chunk in iter(
            lambda: file.read(1024 * 1024),
            b""
        ):

            sha256.update(chunk)

    return sha256.hexdigest()


class NGODemandPredictor:

    def __init__(self, package_root=None):

        self.package_root = (
            Path(package_root).resolve()
            if package_root is not None
            else PACKAGE_ROOT
        )

        metadata_path = (
            self.package_root /
            "models/model_metadata.json"
        )

        with open(
            metadata_path,
            "r",
            encoding="utf-8"
        ) as file:

            self.metadata = json.load(file)

        model_path = (
            self.package_root /
            "models" /
            self.metadata["model_filename"]
        )

        source_path = (
            self.package_root /
            "src/foodbridge_preprocessing.py"
        )

        if calculate_sha256(model_path) != (
            self.metadata["model_sha256"]
        ):

            raise RuntimeError(
                "Model integrity verification failed."
            )

        if calculate_sha256(source_path) != (
            self.metadata["preprocessing_sha256"]
        ):

            raise RuntimeError(
                "Preprocessing integrity verification failed."
            )

        source_directory = str(source_path.parent)

        if source_directory not in sys.path:

            sys.path.insert(0, source_directory)

        import foodbridge_preprocessing

        if calculate_sha256(
            Path(foodbridge_preprocessing.__file__)
        ) != self.metadata["preprocessing_sha256"]:

            raise RuntimeError(
                "Imported preprocessing module differs."
            )

        # Load only trusted, verified local artifacts.

        self.pipeline = joblib.load(model_path)

        self.features = self.metadata["input_features"]

    def predict_batch(self, records):

        if not isinstance(records, (list, tuple)):

            raise ValueError(
                "Batch input must be a list or tuple."
            )

        if not records:

            raise ValueError(
                "Batch input cannot be empty."
            )

        validated_records = [
            validate_input(record, self.metadata)

            for record in records
        ]

        dataframe = pd.DataFrame(
            validated_records,
            columns=self.features
        )

        with threadpool_limits(limits=2):

            predictions = np.asarray(
                self.pipeline.predict(dataframe),
                dtype=np.float64
            )

        if predictions.shape != (len(records),):

            raise RuntimeError(
                "Unexpected prediction shape."
            )

        if not np.isfinite(predictions).all():

            raise RuntimeError(
                "Non-finite prediction detected."
            )

        if (predictions < 0).any():

            raise RuntimeError(
                "Negative demand prediction detected."
            )

        return [
            {
                "predicted_meal_demand": float(value),

                "model_version":
                    self.metadata["model_version"],

                "forecast_horizon_days": 1,

                "status": "SUCCESS"
            }

            for value in predictions
        ]

    def predict(self, record):

        return self.predict_batch([record])[0]

    def predict_with_allocation(
        self,
        record,
        available_food_stock
    ):

        prediction = self.predict(record)

        allocation = calculate_allocation(

            predicted_demand=prediction[
                "predicted_meal_demand"
            ],

            available_food_stock=
                available_food_stock,

            daily_capacity_meals=
                record["daily_capacity_meals"]
        )

        return {
            **prediction,
            **allocation
        }
