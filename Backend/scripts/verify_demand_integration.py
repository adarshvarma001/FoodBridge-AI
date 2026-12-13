"""Functional verification of NGO demand integration."""

import math
from datetime import date
from unittest.mock import patch
from uuid import uuid4

from sqlalchemy import func, select

from app import create_app
from app.core.exceptions import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ServiceUnavailableError,
    ValidationError,
)
from app.extensions import db
from app.ml.loader import get_ngo_demand_predictor
from app.models import (
    DemandPrediction,
    NGODailyDemand,
    NGOProfile,
    User,
)
from app.modules.predictions.demand import (
    build_demand_input,
    get_forecast_ngo,
    get_latest_demand_prediction,
    get_ngo_demand_history,
    normalize_demand_categories,
    predict_ngo_demand,
)

passed = 0
failed = 0

temporary_ngos = []
temporary_users = []

FORECAST_DATE = date(2026, 12, 12)

HISTORICAL_FEATURES = {
    "previous_day_demand": 290,
    "previous_week_avg_demand": 282.43,
    "previous_month_avg_demand": 290.23,
}


def check(condition, message):
    global passed, failed

    if condition:
        passed += 1
        print(f"[PASS] {message}")
    else:
        failed += 1
        print(f"[FAIL] {message}")


def section(title):
    print(f"\n{title}")
    print("=" * 60)


def expect_error(error_type, operation, message):
    try:
        operation()

    except error_type:
        check(True, message)

    except Exception as exc:  # noqa: BLE001
        check(
            False,
            f"{message}: unexpected {type(exc).__name__}: {exc}",
        )

    else:
        check(
            False,
            f"{message}: expected exception not raised",
        )

    finally:
        db.session.rollback()


def prediction_count(ngo_id):
    return db.session.scalar(
        select(func.count(DemandPrediction.id)).where(DemandPrediction.ngo_id == ngo_id)
    )


def create_test_ngo(
    source_ngo,
    *,
    verified=True,
    active=True,
    user_active=True,
    with_address=True,
    capacity=500,
    ngo_type="community_kitchen",
    beneficiary_group="mixed_community",
):
    """Create an isolated temporary NGO."""

    source_user = db.session.get(
        User,
        source_ngo.user_id,
    )

    unique_id = uuid4().hex

    user = User(
        id=uuid4(),
        full_name="Temporary Demand Test User",
        email=f"demand-test-{unique_id}@example.com",
        password_hash=source_user.password_hash,
        role="NGO",
        is_active=user_active,
    )

    db.session.add(user)
    db.session.flush()

    ngo = NGOProfile(
        id=uuid4(),
        user_id=user.id,
        organization_name=(f"Temporary Demand NGO {unique_id[:8]}"),
        registration_number=f"TEST-{unique_id}",
        ngo_type=ngo_type,
        beneficiary_group=beneficiary_group,
        daily_capacity_meals=capacity,
        current_beneficiaries=300,
        accepted_food_categories=[
            "vegetarian",
            "vegan",
        ],
        address_id=(source_ngo.address_id if with_address else None),
        is_verified=verified,
        is_active=active,
    )

    db.session.add(ngo)

    temporary_users.append(user.id)
    temporary_ngos.append(ngo.id)

    ngo_id = ngo.id

    db.session.commit()

    return ngo_id


def generate(
    ngo_id,
    *,
    forecast_date=FORECAST_DATE,
    historical_features=None,
    is_holiday=False,
):
    if historical_features is None:
        historical_features = HISTORICAL_FEATURES.copy()

    return predict_ngo_demand(
        ngo_id=ngo_id,
        forecast_date=forecast_date,
        historical_features=historical_features,
        is_holiday=is_holiday,
    )


def verify_profile_validation(source_ngo):
    section("NGO PROFILE VALIDATION")

    valid_id = create_test_ngo(source_ngo)

    profile = get_forecast_ngo(valid_id)

    check(
        profile.id == valid_id,
        "Valid NGO retrieved",
    )

    check(
        profile.is_verified,
        "Temporary NGO verified",
    )

    check(
        profile.is_active,
        "Temporary NGO active",
    )

    db.session.rollback()

    cases = [
        (
            {"verified": False},
            ForbiddenError,
            "Unverified NGO rejected",
        ),
        (
            {"active": False},
            ForbiddenError,
            "Inactive NGO rejected",
        ),
        (
            {"user_active": False},
            ForbiddenError,
            "Inactive NGO user rejected",
        ),
        (
            {"with_address": False},
            ConflictError,
            "NGO without address rejected",
        ),
        (
            {"capacity": 0},
            ConflictError,
            "Zero capacity NGO rejected",
        ),
    ]

    for options, error_type, message in cases:
        ngo_id = create_test_ngo(
            source_ngo,
            **options,
        )

        expect_error(
            error_type,
            lambda ngo_id=ngo_id: generate(ngo_id),
            message,
        )

        check(
            prediction_count(ngo_id) == 0,
            f"{message}: no predictions persisted",
        )

    expect_error(
        NotFoundError,
        lambda: generate(uuid4()),
        "Missing NGO rejected",
    )

    return valid_id


def verify_categories(source_ngo):
    section("CATEGORY NORMALIZATION")

    predictor = get_ngo_demand_predictor()

    normalized = normalize_demand_categories(
        {
            "city": "hyderabad",
            "ngo_type": "community_kitchen",
            "beneficiary_group": "mixed_community",
        },
        predictor.metadata,
    )

    check(
        normalized["city"] == "Hyderabad",
        "City normalized",
    )

    check(
        normalized["ngo_type"] == "Community Kitchen",
        "NGO type normalized",
    )

    check(
        normalized["beneficiary_group"] == "Mixed Community",
        "Beneficiary group normalized",
    )

    for feature, invalid_value in [
        ("city", "Unsupported City"),
        ("ngo_type", "unknown_type"),
        ("beneficiary_group", "general"),
        ("beneficiary_group", None),
    ]:
        features = {
            "city": "Hyderabad",
            "ngo_type": "Community Kitchen",
            "beneficiary_group": "Mixed Community",
        }

        features[feature] = invalid_value

        expect_error(
            ValidationError,
            lambda features=features: normalize_demand_categories(
                features,
                predictor.metadata,
            ),
            f"Invalid category rejected: {feature}",
        )

    for options in [
        {"beneficiary_group": "general"},
        {"ngo_type": "unknown_type"},
    ]:
        ngo_id = create_test_ngo(
            source_ngo,
            **options,
        )

        expect_error(
            ValidationError,
            lambda ngo_id=ngo_id: generate(ngo_id),
            f"Unsupported NGO profile rejected: {options}",
        )

        check(
            prediction_count(ngo_id) == 0,
            "Unsupported profile creates no predictions",
        )


def verify_feature_construction(ngo_id):
    section("FEATURE CONSTRUCTION")

    ngo = get_forecast_ngo(ngo_id)

    features = build_demand_input(
        ngo,
        FORECAST_DATE,
        HISTORICAL_FEATURES,
        is_holiday=False,
    )

    predictor = get_ngo_demand_predictor()

    check(
        set(features) == set(predictor.features),
        "Exactly twelve expected model features",
    )

    expected = {
        "city": "Hyderabad",
        "ngo_type": "community_kitchen",
        "beneficiary_group": "mixed_community",
        "daily_capacity_meals": 500,
        "current_beneficiaries": 300,
        "previous_day_demand": 290,
        "previous_week_avg_demand": 282.43,
        "previous_month_avg_demand": 290.23,
        "day_of_week": 5,
        "month": 12,
        "is_weekend": 1,
        "is_holiday": 0,
    }

    for feature, value in expected.items():
        check(
            features[feature] == value,
            f"Correct feature: {feature}",
        )

    weekday_features = build_demand_input(
        ngo,
        date(2026, 12, 14),
        HISTORICAL_FEATURES,
        is_holiday=True,
    )

    check(
        weekday_features["day_of_week"] == 0,
        "Monday encoded correctly",
    )

    check(
        weekday_features["is_weekend"] == 0,
        "Weekday encoded correctly",
    )

    check(
        weekday_features["is_holiday"] == 1,
        "Holiday encoded correctly",
    )

    db.session.rollback()


def verify_input_validation(ngo_id):
    section("INPUT VALIDATION")

    invalid_inputs = [
        (
            {"previous_day_demand": -10},
            "Negative previous day demand",
        ),
        (
            {"previous_day_demand": 12.5},
            "Fractional previous day demand",
        ),
        (
            {"previous_day_demand": True},
            "Boolean previous day demand",
        ),
        (
            {"previous_day_demand": "290"},
            "String previous day demand",
        ),
        (
            {"previous_week_avg_demand": -1},
            "Negative weekly demand",
        ),
        (
            {"previous_month_avg_demand": float("nan")},
            "NaN monthly demand",
        ),
        (
            {"previous_week_avg_demand": float("inf")},
            "Infinite weekly demand",
        ),
        (
            {"unexpected_feature": 10},
            "Unexpected historical feature",
        ),
    ]

    for changes, label in invalid_inputs:
        features = {
            **HISTORICAL_FEATURES,
            **changes,
        }

        expect_error(
            ValidationError,
            lambda features=features: generate(
                ngo_id,
                historical_features=features,
            ),
            f"{label} rejected",
        )

    missing = HISTORICAL_FEATURES.copy()
    missing.pop("previous_day_demand")

    expect_error(
        ValidationError,
        lambda: generate(
            ngo_id,
            historical_features=missing,
        ),
        "Missing historical feature rejected",
    )

    expect_error(
        ValidationError,
        lambda: generate(
            ngo_id,
            historical_features=[],
        ),
        "Non-dictionary history rejected",
    )

    expect_error(
        ValidationError,
        lambda: generate(
            ngo_id,
            forecast_date="2026-12-12",
        ),
        "Invalid forecast date rejected",
    )

    expect_error(
        ValidationError,
        lambda: generate(
            ngo_id,
            is_holiday=1,
        ),
        "Invalid holiday type rejected",
    )

    check(
        prediction_count(ngo_id) == 0,
        "Invalid inputs create no predictions",
    )


def verify_prediction(ngo_id):
    section("MODEL INFERENCE AND PERSISTENCE")

    result = generate(ngo_id)

    print(f"Predicted meal demand: {result['predicted_meal_demand']:.2f}")

    check(
        result["ngo_id"] == str(ngo_id),
        "Correct NGO identifier",
    )

    check(
        result["forecast_date"] == FORECAST_DATE.isoformat(),
        "Correct forecast date",
    )

    check(
        math.isfinite(result["predicted_meal_demand"]),
        "Prediction is finite",
    )

    check(
        result["predicted_meal_demand"] >= 0,
        "Prediction is non-negative",
    )

    check(
        result["model_version"] == "foodbridge_ngo_demand_v1",
        "Correct model version",
    )

    check(
        result["forecast_horizon_days"] == 1,
        "Correct forecast horizon",
    )

    check(
        len(result["input_features"]) == 12,
        "Complete feature snapshot returned",
    )

    check(
        result["input_features"]["ngo_type"] == "Community Kitchen",
        "Normalized NGO type persisted",
    )

    check(
        result["input_features"]["beneficiary_group"] == "Mixed Community",
        "Normalized beneficiary group persisted",
    )

    check(
        prediction_count(ngo_id) == 1,
        "Prediction persisted successfully",
    )

    record = db.session.scalar(
        select(DemandPrediction).where(DemandPrediction.ngo_id == ngo_id)
    )

    check(
        str(record.id) == result["id"],
        "Persisted prediction identifier matches",
    )

    check(
        record.input_features == result["input_features"],
        "Persisted feature snapshot matches",
    )

    check(
        record.predicted_meal_demand == result["predicted_meal_demand"],
        "Persisted prediction value matches",
    )

    predictor = get_ngo_demand_predictor()

    direct = predictor.predict(result["input_features"])

    check(
        math.isclose(
            direct["predicted_meal_demand"],
            result["predicted_meal_demand"],
            rel_tol=1e-9,
        ),
        "Service output matches direct model inference",
    )

    return result


def verify_history(ngo_id, first_result):
    section("LATEST FORECAST AND HISTORY")

    latest = get_latest_demand_prediction(
        ngo_id,
        FORECAST_DATE,
    )

    check(
        latest["id"] == first_result["id"],
        "Latest prediction retrieved",
    )

    second_result = generate(ngo_id)

    check(
        second_result["id"] != first_result["id"],
        "Repeated prediction creates new record",
    )

    check(
        prediction_count(ngo_id) == 2,
        "Repeated predictions preserved",
    )

    latest = get_latest_demand_prediction(
        ngo_id,
        FORECAST_DATE,
    )

    check(
        latest["id"] == second_result["id"],
        "Newest prediction selected",
    )

    other_date = date(2026, 12, 13)

    third_result = generate(
        ngo_id,
        forecast_date=other_date,
    )

    check(
        prediction_count(ngo_id) == 3,
        "Multiple forecast dates supported",
    )

    history = get_ngo_demand_history(ngo_id)

    check(
        len(history) == 3,
        "Complete history returned",
    )

    check(
        history[0]["id"] == third_result["id"],
        "History ordered newest first",
    )

    filtered = get_ngo_demand_history(
        ngo_id,
        forecast_date=FORECAST_DATE,
    )

    check(
        len(filtered) == 2,
        "History filtered by forecast date",
    )

    check(
        all(item["forecast_date"] == FORECAST_DATE.isoformat() for item in filtered),
        "Filtered records contain correct date",
    )

    check(
        get_ngo_demand_history(
            ngo_id,
            forecast_date=date(2026, 12, 20),
        )
        == [],
        "Missing forecast history returns empty list",
    )

    expect_error(
        NotFoundError,
        lambda: get_latest_demand_prediction(
            ngo_id,
            date(2026, 12, 20),
        ),
        "Missing latest forecast rejected",
    )

    expect_error(
        NotFoundError,
        lambda: get_ngo_demand_history(uuid4()),
        "Missing NGO history rejected",
    )

    expect_error(
        NotFoundError,
        lambda: get_latest_demand_prediction(
            uuid4(),
            FORECAST_DATE,
        ),
        "Missing NGO latest forecast rejected",
    )


def verify_failure_handling(ngo_id):
    section("FAILURE HANDLING AND ATOMICITY")

    original_count = prediction_count(ngo_id)

    with patch(
        "app.modules.predictions.demand.get_ngo_demand_predictor",
        side_effect=RuntimeError("Simulated unavailable model"),
    ):
        expect_error(
            ServiceUnavailableError,
            lambda: generate(ngo_id),
            "Unavailable model handled",
        )

    check(
        prediction_count(ngo_id) == original_count,
        "Model loading failure persists no records",
    )

    predictor = get_ngo_demand_predictor()

    with patch.object(
        predictor,
        "predict",
        side_effect=RuntimeError("Simulated inference failure"),
    ):
        expect_error(
            ServiceUnavailableError,
            lambda: generate(ngo_id),
            "Inference failure handled",
        )

    check(
        prediction_count(ngo_id) == original_count,
        "Inference failure persists no records",
    )

    valid_result = {
        "predicted_meal_demand": 300.0,
        "model_version": "foodbridge_ngo_demand_v1",
        "forecast_horizon_days": 1,
        "status": "SUCCESS",
    }

    invalid_results = [
        (
            {"predicted_meal_demand": -100},
            "Negative prediction",
        ),
        (
            {"predicted_meal_demand": float("nan")},
            "NaN prediction",
        ),
        (
            {"predicted_meal_demand": float("inf")},
            "Infinite prediction",
        ),
        (
            {"predicted_meal_demand": True},
            "Boolean prediction",
        ),
        (
            {"predicted_meal_demand": None},
            "Missing prediction value",
        ),
        (
            {"model_version": "invalid_version"},
            "Incorrect model version",
        ),
        (
            {"forecast_horizon_days": 7},
            "Incorrect forecast horizon",
        ),
        (
            {"status": "FAILED"},
            "Unsuccessful prediction status",
        ),
    ]

    for changes, label in invalid_results:
        with patch.object(
            predictor,
            "predict",
            return_value={
                **valid_result,
                **changes,
            },
        ):
            expect_error(
                ServiceUnavailableError,
                lambda: generate(ngo_id),
                f"{label} rejected",
            )

        check(
            prediction_count(ngo_id) == original_count,
            f"{label}: no record persisted",
        )

    with patch.object(
        predictor,
        "predict",
        return_value=None,
    ):
        expect_error(
            ServiceUnavailableError,
            lambda: generate(ngo_id),
            "Invalid response structure rejected",
        )

    check(
        prediction_count(ngo_id) == original_count,
        "Invalid response creates no records",
    )

    with patch(
        "app.modules.predictions.demand.serialize_demand_prediction",
        side_effect=RuntimeError("Simulated failure after database flush"),
    ):
        expect_error(
            RuntimeError,
            lambda: generate(ngo_id),
            "Post-flush failure handled",
        )

    check(
        prediction_count(ngo_id) == original_count,
        "Post-flush failure rolls back prediction",
    )

    result = generate(ngo_id)

    check(
        result["predicted_meal_demand"] >= 0,
        "Successful retry after failures",
    )

    check(
        prediction_count(ngo_id) == original_count + 1,
        "Retry persists exactly one prediction",
    )


def cleanup():
    section("CLEANUP")

    db.session.rollback()

    for ngo_id in temporary_ngos:
        predictions = db.session.scalars(
            select(DemandPrediction).where(DemandPrediction.ngo_id == ngo_id)
        ).all()

        for prediction in predictions:
            db.session.delete(prediction)

        history = db.session.scalars(
            select(NGODailyDemand).where(NGODailyDemand.ngo_id == ngo_id)
        ).all()

        for record in history:
            db.session.delete(record)

    db.session.flush()

    for ngo_id in temporary_ngos:
        ngo = db.session.get(
            NGOProfile,
            ngo_id,
        )

        if ngo is not None:
            db.session.delete(ngo)

    db.session.flush()

    for user_id in temporary_users:
        user = db.session.get(
            User,
            user_id,
        )

        if user is not None:
            db.session.delete(user)

    db.session.commit()

    check(
        all(prediction_count(ngo_id) == 0 for ngo_id in temporary_ngos),
        "Temporary predictions removed",
    )

    check(
        all(db.session.get(NGOProfile, ngo_id) is None for ngo_id in temporary_ngos),
        "Temporary NGO profiles removed",
    )

    check(
        all(db.session.get(User, user_id) is None for user_id in temporary_users),
        "Temporary users removed",
    )

    print(f"Temporary NGOs cleaned: {len(temporary_ngos)}")

    print(f"Temporary users cleaned: {len(temporary_users)}")


def main():
    app = create_app()

    with app.app_context():
        source_ngo = db.session.scalar(
            select(NGOProfile).where(
                NGOProfile.organization_name == "Demo NGO",
                NGOProfile.is_verified.is_(True),
                NGOProfile.is_active.is_(True),
                NGOProfile.address_id.is_not(None),
            )
        )

        if source_ngo is None:
            raise RuntimeError("Verified Demo NGO with address required.")

        initial_daily_count = db.session.scalar(select(func.count(NGODailyDemand.id)))

        initial_prediction_count = db.session.scalar(
            select(func.count(DemandPrediction.id))
        )

        try:
            ngo_id = verify_profile_validation(source_ngo)

            verify_categories(source_ngo)

            verify_feature_construction(ngo_id)

            verify_input_validation(ngo_id)

            first_result = verify_prediction(ngo_id)

            verify_history(
                ngo_id,
                first_result,
            )

            verify_failure_handling(ngo_id)

        finally:
            cleanup()

        check(
            db.session.scalar(select(func.count(NGODailyDemand.id)))
            == initial_daily_count,
            "Original daily demand count preserved",
        )

        check(
            db.session.scalar(select(func.count(DemandPrediction.id)))
            == initial_prediction_count,
            "Original prediction count preserved",
        )

        db.session.refresh(source_ngo)

        check(
            source_ngo.beneficiary_group == "general",
            "Original Demo NGO category preserved",
        )

    section("NGO DEMAND INTEGRATION VERIFICATION")

    print(f"Passed: {passed}")
    print(f"Failed: {failed}")
    print(f"Total: {passed + failed}")

    if failed:
        print("STATUS: NGO_DEMAND_INTEGRATION_FAILED")
        raise SystemExit(1)

    print("STATUS: NGO_DEMAND_INTEGRATION_VERIFIED")


if __name__ == "__main__":
    main()
