"""Regression and integration tests for urgency prediction."""

import hashlib
import json
import math

import pytest

from src.config import (
    MODEL_PATH,
    MODEL_VERSION,
    EXPECTED_MODEL_SHA256,
    FEATURES,
    TARGET_CLASSES,
)


def test_model_file_exists():

    assert MODEL_PATH.is_file()


def test_model_checksum():

    checksum = hashlib.sha256(
        MODEL_PATH.read_bytes()
    ).hexdigest()

    assert checksum == EXPECTED_MODEL_SHA256


def test_model_version(predictor):

    assert predictor.version == MODEL_VERSION


def test_model_features(predictor):

    assert predictor.features == FEATURES


def test_model_classes(predictor):

    assert list(
        predictor.label_encoder.classes_
    ) == TARGET_CLASSES


def test_model_algorithm(predictor):

    model = predictor.pipeline.named_steps["model"]

    assert type(model).__name__ == "LogisticRegression"


def test_model_information(predictor):

    info = predictor.get_model_info()

    assert info["model_version"] == MODEL_VERSION
    assert len(info["input_features"]) == 10
    assert len(info["target_classes"]) == 3
    assert len(info["allowed_categories"]) == 4


def test_successful_prediction(predictor, valid_input):

    result = predictor.predict(valid_input)

    assert result["success"] is True
    assert result["eligible"] is True
    assert result["eligibility_status"] == "ELIGIBLE"
    assert result["urgency_level"] in TARGET_CLASSES


def test_reference_prediction(predictor, valid_input):

    result = predictor.predict(valid_input)

    assert result["urgency_level"] == "MEDIUM"

    assert result["confidence"] == pytest.approx(
        0.973475,
        abs=0.00001,
    )


def test_probability_range(predictor, valid_input):

    result = predictor.predict(valid_input)

    probabilities = result["probabilities"]

    assert set(probabilities) == set(TARGET_CLASSES)

    assert all(
        0 <= value <= 1
        for value in probabilities.values()
    )


def test_probability_sum(predictor, valid_input):

    result = predictor.predict(valid_input)

    assert math.isclose(
        sum(result["probabilities"].values()),
        1.0,
        abs_tol=0.00001,
    )


def test_confidence_consistency(predictor, valid_input):

    result = predictor.predict(valid_input)

    assert result["confidence"] == max(
        result["probabilities"].values()
    )


def test_repeated_prediction_consistency(
    predictor,
    valid_input,
):

    first = predictor.predict(valid_input)
    second = predictor.predict(valid_input)

    assert first == second


def test_expired_food_prediction_blocked(
    predictor,
    valid_input,
):

    valid_input["remaining_usable_hours"] = 0
    valid_input["pickup_deadline_hours"] = 0

    result = predictor.predict(valid_input)

    assert result["success"] is False
    assert result["eligibility_status"] == "REJECTED"
    assert result["urgency_level"] is None
    assert result["probabilities"] is None


def test_review_prediction_blocked(
    predictor,
    valid_input,
):

    valid_input["remaining_usable_hours"] = 2
    valid_input["pickup_deadline_hours"] = 1.75

    result = predictor.predict(valid_input)

    assert result["success"] is False
    assert result["eligibility_status"] == "REVIEW"
    assert result["urgency_level"] is None


def test_zero_deadline_prediction_blocked(
    predictor,
    valid_input,
):

    valid_input["pickup_deadline_hours"] = 0

    result = predictor.predict(valid_input)

    assert result["success"] is False
    assert result["eligibility_status"] == "REVIEW"


def test_invalid_input_prediction_blocked(predictor):

    result = predictor.predict(None)

    assert result["success"] is False
    assert result["eligibility_status"] == "REJECTED"


def test_json_serialization(predictor, valid_input):

    result = predictor.predict(valid_input)

    serialized = json.dumps(
        result,
        allow_nan=False,
    )

    assert json.loads(serialized) == result


def test_batch_prediction(predictor, valid_input):

    expired_input = {
        **valid_input,
        "remaining_usable_hours": 0,
        "pickup_deadline_hours": 0,
    }

    donations = [
        valid_input,
        expired_input,
        None,
    ]

    results = predictor.predict_batch(donations)

    assert len(results) == 3

    assert results[0]["success"] is True
    assert results[1]["success"] is False
    assert results[2]["success"] is False


def test_batch_consistency(predictor, valid_input):

    donations = [
        valid_input,
        valid_input.copy(),
        None,
    ]

    batch_results = predictor.predict_batch(donations)

    individual_results = [
        predictor.predict(donation)
        for donation in donations
    ]

    assert batch_results == individual_results


def test_empty_batch(predictor):

    assert predictor.predict_batch([]) == []


@pytest.mark.parametrize(
    "data",
    [
        None,
        {},
        "invalid",
        123,
    ],
)
def test_invalid_batch_type(predictor, data):

    with pytest.raises(TypeError):
        predictor.predict_batch(data)


def test_input_not_modified(predictor, valid_input):

    original = valid_input.copy()

    predictor.predict(valid_input)

    assert valid_input == original