import json
import math
import unittest

from pathlib import Path

import numpy as np

from src.predict import NGODemandPredictor
from src.allocation import calculate_allocation
from src.validation import validate_input


ROOT = Path(__file__).resolve().parents[1]


class TestNGODemandModel(unittest.TestCase):

    @classmethod
    def setUpClass(cls):

        cls.predictor = NGODemandPredictor(ROOT)

        with open(
            ROOT / "tests/sample_inputs.json",
            encoding="utf-8"
        ) as file:

            cls.samples = json.load(file)

        cls.sample = cls.samples[0]

    def test_model_loading(self):

        self.assertIsNotNone(
            self.predictor.pipeline
        )

    def test_feature_count(self):

        self.assertEqual(
            len(self.predictor.features),
            12
        )

    def test_valid_input(self):

        validated = validate_input(
            self.sample,
            self.predictor.metadata
        )

        self.assertEqual(
            len(validated),
            12
        )

    def test_single_prediction(self):

        result = self.predictor.predict(
            self.sample
        )

        self.assertEqual(
            result["status"],
            "SUCCESS"
        )

        self.assertTrue(
            math.isfinite(
                result["predicted_meal_demand"]
            )
        )

        self.assertGreaterEqual(
            result["predicted_meal_demand"],
            0
        )

    def test_batch_prediction(self):

        results = self.predictor.predict_batch(
            self.samples
        )

        self.assertEqual(
            len(results),
            len(self.samples)
        )

    def test_single_batch_equivalence(self):

        single = self.predictor.predict(
            self.sample
        )

        batch = self.predictor.predict_batch(
            self.samples
        )

        self.assertTrue(
            np.isclose(
                single["predicted_meal_demand"],
                batch[0]["predicted_meal_demand"],
                rtol=1e-8,
                atol=1e-8
            )
        )

    def test_repeatability(self):

        first = self.predictor.predict(
            self.sample
        )

        second = self.predictor.predict(
            self.sample
        )

        self.assertEqual(first, second)

    def test_missing_feature(self):

        record = dict(self.sample)

        record.pop("city")

        with self.assertRaises(ValueError):

            self.predictor.predict(record)

    def test_unexpected_feature(self):

        record = dict(self.sample)

        record["available_food_stock"] = 100

        with self.assertRaises(ValueError):

            self.predictor.predict(record)

    def test_unknown_category(self):

        record = dict(self.sample)

        record["city"] = "UNKNOWN_CITY"

        with self.assertRaises(ValueError):

            self.predictor.predict(record)

    def test_negative_capacity(self):

        record = dict(self.sample)

        record["daily_capacity_meals"] = -100

        with self.assertRaises(ValueError):

            self.predictor.predict(record)

    def test_nonfinite_value(self):

        for value in [
            float("nan"),
            float("inf")
        ]:

            record = dict(self.sample)

            record["previous_week_avg_demand"] = value

            with self.assertRaises(ValueError):

                self.predictor.predict(record)

    def test_invalid_month(self):

        record = dict(self.sample)

        record["month"] = 13

        with self.assertRaises(ValueError):

            self.predictor.predict(record)

    def test_invalid_weekday(self):

        record = dict(self.sample)

        record["day_of_week"] = 7

        with self.assertRaises(ValueError):

            self.predictor.predict(record)

    def test_invalid_weekend(self):

        record = dict(self.sample)

        record["is_weekend"] = (
            1 - record["is_weekend"]
        )

        with self.assertRaises(ValueError):

            self.predictor.predict(record)

    def test_invalid_holiday(self):

        record = dict(self.sample)

        record["is_holiday"] = 2

        with self.assertRaises(ValueError):

            self.predictor.predict(record)

    def test_empty_batch(self):

        with self.assertRaises(ValueError):

            self.predictor.predict_batch([])

    def test_allocation_calculation(self):

        result = calculate_allocation(
            800,
            200,
            650
        )

        self.assertEqual(
            result["unmet_demand"],
            600
        )

        self.assertEqual(
            result["recommended_additional_meals"],
            450
        )

        self.assertEqual(
            result["demand_beyond_capacity"],
            150
        )

    def test_sufficient_stock(self):

        result = calculate_allocation(
            500,
            600,
            800
        )

        self.assertEqual(
            result["unmet_demand"],
            0
        )

        self.assertEqual(
            result["recommended_additional_meals"],
            0
        )

    def test_zero_capacity(self):

        result = calculate_allocation(
            500,
            0,
            0
        )

        self.assertEqual(
            result["recommended_additional_meals"],
            0
        )

    def test_invalid_stock(self):

        with self.assertRaises(ValueError):

            calculate_allocation(
                500,
                -10,
                600
            )

    def test_integrated_prediction(self):

        result = (
            self.predictor.predict_with_allocation(
                self.sample,
                available_food_stock=100
            )
        )

        self.assertGreaterEqual(
            result["unmet_demand"],
            0
        )

        self.assertGreaterEqual(
            result["recommended_additional_meals"],
            0
        )

        self.assertLessEqual(
            result["recommended_additional_meals"],
            result["unmet_demand"]
        )


if __name__ == "__main__":

    unittest.main(verbosity=2)
