"""Standalone inference module for FoodBridge AI."""

import hashlib
import json
import logging

import joblib
import numpy as np
import pandas as pd

from sklearn.utils.validation import check_is_fitted

from src.config import (
    MODEL_PATH,
    MODEL_VERSION,
    FEATURES,
    TARGET_CLASSES,
    EXPECTED_MODEL_SHA256,
)

from src.validation import extract_allowed_categories

from src.eligibility import check_food_eligibility


logger = logging.getLogger(__name__)


class UrgencyPredictor:
    """Reusable FoodBridge AI urgency prediction service."""

    def __init__(self):
        """Initialize and verify the trained model."""

        self.model_path = MODEL_PATH

        self.pipeline = None
        self.label_encoder = None
        self.features = None
        self.version = None
        self.allowed_categories = None

        self.load_model()

    def load_model(self):
        """Load and verify the original trusted model."""

        if not self.model_path.is_file():

            raise FileNotFoundError(
                f"Model not found: {self.model_path}"
            )

        # Verify model integrity

        checksum = hashlib.sha256(
            self.model_path.read_bytes()
        ).hexdigest()

        if checksum != EXPECTED_MODEL_SHA256:

            raise ValueError(
                "Model checksum verification failed."
            )

        # Load trusted model artifact

        package = joblib.load(self.model_path)

        required_keys = {
            "model",
            "label_encoder",
            "features",
            "version",
        }

        if not required_keys.issubset(package):

            raise ValueError(
                "Invalid model package structure."
            )

        self.pipeline = package["model"]

        self.label_encoder = package["label_encoder"]

        self.features = list(package["features"])

        self.version = package["version"]

        # Verify model version

        if self.version != MODEL_VERSION:

            raise ValueError(
                "Model version mismatch."
            )

        # Verify input features

        if self.features != FEATURES:

            raise ValueError(
                "Model feature order mismatch."
            )

        # Verify target classes

        if list(self.label_encoder.classes_) != TARGET_CLASSES:

            raise ValueError(
                "Model target classes mismatch."
            )

        # Verify fitted components

        check_is_fitted(self.pipeline)

        check_is_fitted(self.label_encoder)

        # Extract categorical schema

        self.allowed_categories = (
            extract_allowed_categories(self.pipeline)
        )

        logger.info(
            "Urgency model loaded successfully: %s",
            self.version,
        )

    def get_model_info(self):
        """Return model metadata."""

        return {
            "model_name": "FoodBridge AI Urgency Prediction",
            "model_version": self.version,
            "algorithm": type(
                self.pipeline.named_steps["model"]
            ).__name__,
            "input_features": self.features,
            "target_classes":
                self.label_encoder.classes_.tolist(),
            "allowed_categories": self.allowed_categories,
        }

    def predict(self, data):
        """Validate and predict urgency for one donation."""

        # Validation and preliminary eligibility

        eligibility = check_food_eligibility(
            data,
            self.allowed_categories,
        )

        # Default structured response

        response = {
            "success": False,
            "model_version": self.version,
            "eligibility_status": eligibility["status"],
            "eligible": eligibility["eligible"],
            "urgency_level": None,
            "confidence": None,
            "probabilities": None,
            "delivery_time_available":
                eligibility["delivery_time_available"],
            "reason": eligibility["reason"],
            "warnings": eligibility["warnings"],
            "errors": eligibility["errors"],
        }

        # Block automatic prediction when necessary

        if not eligibility["eligible"]:

            return response

        # Prepare model input

        input_df = pd.DataFrame(
            [data],
            columns=self.features,
        )

        # Predict encoded class

        prediction = self.pipeline.predict(input_df)

        # Predict class probabilities

        probabilities = self.pipeline.predict_proba(
            input_df
        )[0]

        # Decode predicted urgency

        urgency_level = self.label_encoder.inverse_transform(
            prediction
        )[0]

        # Decode probability class order

        probability_classes = (
            self.label_encoder.inverse_transform(
                self.pipeline.classes_
            )
        )

        probability_dict = {
            str(label): round(float(probability), 6)
            for label, probability in zip(
                probability_classes,
                probabilities,
                strict=True,
            )
        }

        response.update({
            "success": True,
            "urgency_level": str(urgency_level),
            "confidence": round(
                float(np.max(probabilities)),
                6,
            ),
            "probabilities": probability_dict,
            "reason": "Urgency prediction completed.",
        })

        return response

    def predict_batch(self, donations):
        """Predict urgency for multiple donations."""

        if not isinstance(donations, list):

            raise TypeError(
                "Batch input must be a list."
            )

        return [
            self.predict(donation)
            for donation in donations
        ]


def main():
    """Execute a standalone prediction demonstration."""

    predictor = UrgencyPredictor()

    print("\nMODEL INFORMATION")
    print("=" * 60)

    print(
        json.dumps(
            predictor.get_model_info(),
            indent=4,
        )
    )

    # Load a real sample from the existing dataset

    from src.config import DATASET_PATH

    dataset = pd.read_csv(DATASET_PATH)

    eligible_samples = dataset[
        (dataset["quantity_kg"] > 0)
        & (dataset["meal_count"] >= 1)
        & (dataset["remaining_usable_hours"] >= 0.5)
        & (
            dataset["remaining_usable_hours"]
            - dataset["pickup_deadline_hours"]
            >= 0.5
        )
    ]

    if eligible_samples.empty:

        raise ValueError(
            "No eligible sample records found."
        )

    sample = eligible_samples.iloc[0]

    sample_input = sample[FEATURES].to_dict()

    print("\nSAMPLE INPUT")
    print("=" * 60)

    print(
        json.dumps(
            sample_input,
            indent=4,
            default=str,
        )
    )

    print("\nACTUAL URGENCY")
    print("=" * 60)

    print(sample["urgency_level"])

    result = predictor.predict(sample_input)

    print("\nPREDICTION RESPONSE")
    print("=" * 60)

    print(json.dumps(result, indent=4))


if __name__ == "__main__":

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(message)s",
    )

    main()