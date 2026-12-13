"""Functional verification of NGO demand history."""

import math
from datetime import date, datetime, timedelta
from unittest.mock import patch
from uuid import UUID, uuid4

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
    get_latest_demand_prediction,
)
from app.modules.predictions.demand_history import (
    create_daily_demand,
    extract_historical_demand_features,
    get_daily_demand,
    get_demand_history_status,
    get_local_date,
    list_daily_demand,
    predict_ngo_demand_from_history,
    update_daily_demand,
)
from scripts import verify_demand_integration as verification

check = verification.check
section = verification.section
expect_error = verification.expect_error
create_test_ngo = verification.create_test_ngo
prediction_count = verification.prediction_count

FORECAST_DATE = date(2026, 12, 11)

EXPECTED_FEATURES = {
    "previous_day_demand": 390,
    "previous_week_avg_demand": 360.0,
    "previous_month_avg_demand": 245.0,
}


def historical_date(days_ago):
    return FORECAST_DATE - timedelta(days=days_ago)


def demand_data(meals=300):
    return {
        "actual_meal_demand": meals,
        "planned_beneficiaries": 300,
        "daily_capacity_meals": 500,
        "is_holiday": False,
    }


def daily_count(ngo_id):
    return db.session.scalar(
        select(func.count(NGODailyDemand.id)).where(NGODailyDemand.ngo_id == ngo_id)
    )


def verify_empty_history(ngo_id):
    section("EMPTY HISTORY AND READINESS")

    status = get_demand_history_status(
        ngo_id,
        FORECAST_DATE,
    )

    check(
        status["required_days"] == 30,
        "Thirty historical days required",
    )

    check(
        status["available_days"] == 0,
        "No historical records available",
    )

    check(
        status["missing_days"] == 30,
        "Thirty missing dates identified",
    )

    check(
        len(status["missing_dates"]) == 30,
        "Complete missing date list returned",
    )

    check(
        not status["history_complete"],
        "Empty history marked incomplete",
    )

    check(
        list_daily_demand(ngo_id) == [],
        "Empty history returns empty list",
    )

    expect_error(
        ConflictError,
        lambda: extract_historical_demand_features(
            ngo_id,
            FORECAST_DATE,
        ),
        "Feature extraction rejects empty history",
    )

    expect_error(
        ConflictError,
        lambda: predict_ngo_demand_from_history(
            ngo_id,
            FORECAST_DATE,
            is_holiday=False,
        ),
        "Automatic forecast rejects empty history",
    )

    check(
        prediction_count(ngo_id) == 0,
        "Incomplete history creates no prediction",
    )


def verify_creation(ngo_id):
    section("DAILY DEMAND CREATION")

    demand_date = historical_date(30)

    result = create_daily_demand(
        ngo_id,
        demand_date,
        demand_data(100),
    )

    check(
        result["ngo_id"] == str(ngo_id),
        "Correct NGO identifier",
    )

    check(
        result["demand_date"] == demand_date.isoformat(),
        "Correct demand date",
    )

    check(
        result["actual_meal_demand"] == 100,
        "Correct actual meal demand",
    )

    check(
        result["planned_beneficiaries"] == 300,
        "Correct planned beneficiaries",
    )

    check(
        result["daily_capacity_meals"] == 500,
        "Correct daily capacity",
    )

    check(
        result["is_holiday"] is False,
        "Correct holiday value",
    )

    check(
        daily_count(ngo_id) == 1,
        "Daily demand persisted",
    )

    retrieved = get_daily_demand(
        ngo_id,
        demand_date,
    )

    check(
        retrieved["id"] == result["id"],
        "Persisted record retrieved",
    )

    expect_error(
        ConflictError,
        lambda: create_daily_demand(
            ngo_id,
            demand_date,
            demand_data(200),
        ),
        "Duplicate daily demand rejected",
    )

    check(
        daily_count(ngo_id) == 1,
        "Duplicate creates no additional record",
    )

    check(
        get_daily_demand(
            ngo_id,
            demand_date,
        )["actual_meal_demand"]
        == 100,
        "Duplicate does not overwrite original demand",
    )


def verify_input_validation(ngo_id):
    section("DAILY DEMAND INPUT VALIDATION")

    original_count = daily_count(ngo_id)

    for invalid_date in [
        FORECAST_DATE,
        FORECAST_DATE + timedelta(days=1),
        "2026-12-01",
        datetime(2026, 12, 1),
    ]:
        expect_error(
            ValidationError,
            lambda invalid_date=invalid_date: create_daily_demand(
                ngo_id,
                invalid_date,
                demand_data(),
            ),
            f"Invalid demand date rejected: {invalid_date}",
        )

    invalid_values = [
        ("actual_meal_demand", -1),
        ("actual_meal_demand", 12.5),
        ("actual_meal_demand", True),
        ("actual_meal_demand", "300"),
        ("actual_meal_demand", None),
        ("actual_meal_demand", 2_147_483_648),
        ("actual_meal_demand", float("nan")),
        ("actual_meal_demand", float("inf")),
        ("planned_beneficiaries", -1),
        ("planned_beneficiaries", 10.5),
        ("planned_beneficiaries", False),
        ("daily_capacity_meals", -1),
        ("daily_capacity_meals", "500"),
        ("is_holiday", 1),
        ("is_holiday", "false"),
        ("is_holiday", None),
    ]

    for field, value in invalid_values:
        data = demand_data()
        data[field] = value

        expect_error(
            ValidationError,
            lambda data=data: create_daily_demand(
                ngo_id,
                historical_date(31),
                data,
            ),
            f"Invalid {field} rejected: {value}",
        )

    missing = demand_data()
    missing.pop("actual_meal_demand")

    expect_error(
        ValidationError,
        lambda: create_daily_demand(
            ngo_id,
            historical_date(31),
            missing,
        ),
        "Missing required field rejected",
    )

    unexpected = demand_data()
    unexpected["unknown_field"] = 100

    expect_error(
        ValidationError,
        lambda: create_daily_demand(
            ngo_id,
            historical_date(31),
            unexpected,
        ),
        "Unexpected field rejected",
    )

    expect_error(
        ValidationError,
        lambda: create_daily_demand(
            ngo_id,
            historical_date(31),
            [],
        ),
        "Non-dictionary input rejected",
    )

    check(
        daily_count(ngo_id) == original_count,
        "Invalid inputs persist no records",
    )


def verify_updates(ngo_id):
    section("DAILY DEMAND CORRECTIONS")

    demand_date = historical_date(30)

    original = get_daily_demand(
        ngo_id,
        demand_date,
    )

    updated = update_daily_demand(
        ngo_id,
        demand_date,
        {"actual_meal_demand": 150},
    )

    check(
        updated["id"] == original["id"],
        "Correction preserves record identifier",
    )

    check(
        updated["actual_meal_demand"] == 150,
        "Actual demand corrected",
    )

    check(
        updated["planned_beneficiaries"] == 300,
        "Unchanged beneficiary count preserved",
    )

    check(
        updated["daily_capacity_meals"] == 500,
        "Unchanged capacity preserved",
    )

    check(
        daily_count(ngo_id) == 1,
        "Correction creates no duplicate",
    )

    updated = update_daily_demand(
        ngo_id,
        demand_date,
        {
            "planned_beneficiaries": 320,
            "daily_capacity_meals": 550,
            "is_holiday": True,
        },
    )

    check(
        updated["planned_beneficiaries"] == 320,
        "Beneficiary count corrected",
    )

    check(
        updated["daily_capacity_meals"] == 550,
        "Daily capacity corrected",
    )

    check(
        updated["is_holiday"] is True,
        "Holiday value corrected",
    )

    for invalid_data in [
        {},
        [],
        {"actual_meal_demand": -1},
        {"actual_meal_demand": True},
        {"is_holiday": 1},
        {"unknown_field": 100},
    ]:
        expect_error(
            ValidationError,
            lambda invalid_data=invalid_data: update_daily_demand(
                ngo_id,
                demand_date,
                invalid_data,
            ),
            f"Invalid correction rejected: {invalid_data}",
        )

    expect_error(
        NotFoundError,
        lambda: update_daily_demand(
            ngo_id,
            historical_date(31),
            {"actual_meal_demand": 100},
        ),
        "Correction of missing record rejected",
    )

    check(
        get_daily_demand(
            ngo_id,
            demand_date,
        )["actual_meal_demand"]
        == 150,
        "Failed corrections preserve valid record",
    )

    restored = update_daily_demand(
        ngo_id,
        demand_date,
        demand_data(100),
    )

    check(
        restored["actual_meal_demand"] == 100,
        "Original fixture value restored",
    )


def verify_history_population(ngo_id):
    section("HISTORICAL WINDOW POPULATION")

    # Day 30 already contains 100 meals.
    # Deliberately leave day 15 missing.

    for days_ago in range(29, 0, -1):
        if days_ago == 15:
            continue

        meals = 100 + (30 - days_ago) * 10

        create_daily_demand(
            ngo_id,
            historical_date(days_ago),
            demand_data(meals),
        )

    check(
        daily_count(ngo_id) == 29,
        "Twenty-nine historical records persisted",
    )

    status = get_demand_history_status(
        ngo_id,
        FORECAST_DATE,
    )

    check(
        status["available_days"] == 29,
        "Twenty-nine available days identified",
    )

    check(
        status["missing_days"] == 1,
        "Single missing date identified",
    )

    check(
        status["missing_dates"] == [historical_date(15).isoformat()],
        "Exact missing calendar date returned",
    )

    check(
        not status["history_complete"],
        "History gap detected",
    )

    expect_error(
        ConflictError,
        lambda: extract_historical_demand_features(
            ngo_id,
            FORECAST_DATE,
        ),
        "Incomplete window rejects feature extraction",
    )

    expect_error(
        ConflictError,
        lambda: predict_ngo_demand_from_history(
            ngo_id,
            FORECAST_DATE,
            is_holiday=False,
        ),
        "Incomplete window rejects prediction",
    )

    create_daily_demand(
        ngo_id,
        historical_date(15),
        demand_data(250),
    )

    status = get_demand_history_status(
        ngo_id,
        FORECAST_DATE,
    )

    check(
        daily_count(ngo_id) == 30,
        "Thirty historical records persisted",
    )

    check(
        status["available_days"] == 30,
        "Thirty available days identified",
    )

    check(
        status["missing_days"] == 0,
        "No missing historical dates",
    )

    check(
        status["history_complete"],
        "Historical window marked complete",
    )

    check(
        status["history_start_date"] == historical_date(30).isoformat(),
        "Correct historical start date",
    )

    check(
        status["history_end_date"] == historical_date(1).isoformat(),
        "Correct historical end date",
    )


def verify_retrieval(ngo_id):
    section("HISTORY RETRIEVAL")

    history = list_daily_demand(ngo_id)

    check(
        len(history) == 30,
        "Complete daily demand history returned",
    )

    check(
        history[0]["demand_date"] == historical_date(1).isoformat(),
        "Latest daily record returned first",
    )

    check(
        history[-1]["demand_date"] == historical_date(30).isoformat(),
        "Oldest daily record returned last",
    )

    filtered = list_daily_demand(
        ngo_id,
        start_date=historical_date(7),
        end_date=historical_date(1),
    )

    check(
        len(filtered) == 7,
        "Seven-day date filter correct",
    )

    check(
        sum(record["actual_meal_demand"] for record in filtered) == 2520,
        "Filtered weekly demand total correct",
    )

    check(
        len(
            list_daily_demand(
                ngo_id,
                start_date=historical_date(5),
            )
        )
        == 5,
        "Start-date-only filter correct",
    )

    check(
        len(
            list_daily_demand(
                ngo_id,
                end_date=historical_date(25),
            )
        )
        == 6,
        "End-date-only filter correct",
    )

    expect_error(
        ValidationError,
        lambda: list_daily_demand(
            ngo_id,
            start_date=historical_date(1),
            end_date=historical_date(7),
        ),
        "Reversed date range rejected",
    )

    expect_error(
        NotFoundError,
        lambda: get_daily_demand(
            ngo_id,
            historical_date(31),
        ),
        "Missing daily record rejected",
    )


def verify_feature_extraction(ngo_id, second_ngo_id):
    section("FEATURE EXTRACTION AND DATA ISOLATION")

    features = extract_historical_demand_features(
        ngo_id,
        FORECAST_DATE,
    )

    for feature, expected in EXPECTED_FEATURES.items():
        check(
            features[feature] == expected,
            f"Correct {feature}: {expected}",
        )

    check(
        set(features) == set(EXPECTED_FEATURES),
        "Exactly three historical features returned",
    )

    # Older records must not affect the 30-day window.

    create_daily_demand(
        ngo_id,
        historical_date(31),
        demand_data(9999),
    )

    check(
        extract_historical_demand_features(
            ngo_id,
            FORECAST_DATE,
        )
        == EXPECTED_FEATURES,
        "Records outside historical window excluded",
    )

    # Create an independent NGO with different demand.

    for days_ago in range(30, 0, -1):
        create_daily_demand(
            second_ngo_id,
            historical_date(days_ago),
            demand_data(900),
        )

    second_features = extract_historical_demand_features(
        second_ngo_id,
        FORECAST_DATE,
    )

    check(
        second_features
        == {
            "previous_day_demand": 900,
            "previous_week_avg_demand": 900.0,
            "previous_month_avg_demand": 900.0,
        },
        "Second NGO features calculated independently",
    )

    check(
        extract_historical_demand_features(
            ngo_id,
            FORECAST_DATE,
        )
        == EXPECTED_FEATURES,
        "Different NGO records do not contaminate history",
    )

    # Verify that an explicitly recorded zero is valid.

    update_daily_demand(
        ngo_id,
        historical_date(1),
        {"actual_meal_demand": 0},
    )

    zero_features = extract_historical_demand_features(
        ngo_id,
        FORECAST_DATE,
    )

    check(
        zero_features["previous_day_demand"] == 0,
        "Zero demand accepted",
    )

    check(
        zero_features["previous_week_avg_demand"] == 304.29,
        "Zero included in weekly average",
    )

    check(
        zero_features["previous_month_avg_demand"] == 232.0,
        "Zero included in monthly average",
    )

    check(
        get_demand_history_status(
            ngo_id,
            FORECAST_DATE,
        )["history_complete"],
        "Zero demand does not count as missing",
    )

    update_daily_demand(
        ngo_id,
        historical_date(1),
        {"actual_meal_demand": 390},
    )

    check(
        extract_historical_demand_features(
            ngo_id,
            FORECAST_DATE,
        )
        == EXPECTED_FEATURES,
        "Original historical features restored",
    )


def verify_leakage_prevention(ngo_id):
    section("FORECAST CUTOFF AND LEAKAGE PREVENTION")

    # Deliberately insert invalid test fixtures directly
    # into the database to verify defensive filtering.
    # Normal service methods reject these dates.

    for invalid_date in [
        FORECAST_DATE,
        FORECAST_DATE + timedelta(days=1),
    ]:
        db.session.add(
            NGODailyDemand(
                ngo_id=ngo_id,
                demand_date=invalid_date,
                **demand_data(99999),
            )
        )

    db.session.commit()

    check(
        extract_historical_demand_features(
            ngo_id,
            FORECAST_DATE,
        )
        == EXPECTED_FEATURES,
        "Forecast-day and future records excluded",
    )

    tomorrow = FORECAST_DATE + timedelta(days=1)

    status = get_demand_history_status(
        ngo_id,
        tomorrow,
    )

    check(
        not status["history_complete"],
        "Tomorrow history remains incomplete",
    )

    check(
        FORECAST_DATE.isoformat() in status["missing_dates"],
        "Incomplete current day excluded from history",
    )

    expect_error(
        ConflictError,
        lambda: extract_historical_demand_features(
            ngo_id,
            tomorrow,
        ),
        "Incomplete-day demand cannot enter forecast",
    )

    expect_error(
        ValidationError,
        lambda: predict_ngo_demand_from_history(
            ngo_id,
            tomorrow,
            is_holiday=False,
        ),
        "Tomorrow operational forecast rejected",
    )

    expect_error(
        ValidationError,
        lambda: predict_ngo_demand_from_history(
            ngo_id,
            historical_date(1),
            is_holiday=False,
        ),
        "Past operational forecast rejected",
    )

    expect_error(
        ValidationError,
        lambda: predict_ngo_demand_from_history(
            ngo_id,
            "2026-12-11",
            is_holiday=False,
        ),
        "Invalid forecast date type rejected",
    )

    check(
        prediction_count(ngo_id) == 0,
        "Invalid forecast attempts persist no predictions",
    )


def verify_automatic_prediction(ngo_id):
    section("AUTOMATIC NGO DEMAND PREDICTION")

    result = predict_ngo_demand_from_history(
        ngo_id,
        FORECAST_DATE,
        is_holiday=False,
    )

    print(f"Automatic predicted meal demand: {result['predicted_meal_demand']:.2f}")

    check(
        result["ngo_id"] == str(ngo_id),
        "Forecast belongs to correct NGO",
    )

    check(
        result["forecast_date"] == FORECAST_DATE.isoformat(),
        "Correct operational forecast date",
    )

    check(
        result["model_version"] == "foodbridge_ngo_demand_v1",
        "Correct demand model version",
    )

    check(
        result["forecast_horizon_days"] == 1,
        "Correct observation-relative forecast horizon",
    )

    check(
        math.isfinite(result["predicted_meal_demand"]),
        "Automatic prediction is finite",
    )

    check(
        result["predicted_meal_demand"] >= 0,
        "Automatic prediction is non-negative",
    )

    check(
        len(result["input_features"]) == 12,
        "Complete twelve-feature snapshot",
    )

    for feature, expected in EXPECTED_FEATURES.items():
        check(
            result["input_features"][feature] == expected,
            f"Automatic prediction uses correct {feature}",
        )

    check(
        result["input_features"]["daily_capacity_meals"] == 500,
        "Forecast uses NGO profile capacity",
    )

    check(
        result["input_features"]["current_beneficiaries"] == 300,
        "Forecast uses NGO profile beneficiary plan",
    )

    check(
        result["input_features"]["is_holiday"] == 0,
        "Forecast holiday feature correct",
    )

    check(
        prediction_count(ngo_id) == 1,
        "Automatic prediction persisted",
    )

    latest = get_latest_demand_prediction(
        ngo_id,
        FORECAST_DATE,
    )

    check(
        latest["id"] == result["id"],
        "Automatic forecast retrieved successfully",
    )

    direct = get_ngo_demand_predictor().predict(result["input_features"])

    check(
        math.isclose(
            direct["predicted_meal_demand"],
            result["predicted_meal_demand"],
            rel_tol=1e-9,
        ),
        "Automatic forecast matches direct inference",
    )

    return result


def verify_prediction_corrections(ngo_id, original):
    section("HISTORICAL CORRECTIONS AND FORECAST SNAPSHOTS")

    update_daily_demand(
        ngo_id,
        historical_date(1),
        {"actual_meal_demand": 460},
    )

    corrected = extract_historical_demand_features(
        ngo_id,
        FORECAST_DATE,
    )

    check(
        corrected["previous_day_demand"] == 460,
        "Corrected previous-day feature",
    )

    check(
        corrected["previous_week_avg_demand"] == 370.0,
        "Corrected weekly feature",
    )

    check(
        corrected["previous_month_avg_demand"] == 247.33,
        "Corrected monthly feature",
    )

    new_result = predict_ngo_demand_from_history(
        ngo_id,
        FORECAST_DATE,
        is_holiday=True,
    )

    check(
        new_result["id"] != original["id"],
        "New forecast creates independent record",
    )

    check(
        prediction_count(ngo_id) == 2,
        "Both forecast versions preserved",
    )

    check(
        new_result["input_features"]["previous_day_demand"] == 460,
        "New forecast uses corrected history",
    )

    check(
        new_result["input_features"]["is_holiday"] == 1,
        "New forecast uses updated holiday input",
    )

    original_record = db.session.get(
        DemandPrediction,
        UUID(original["id"]),
    )

    check(
        original_record.input_features["previous_day_demand"] == 390,
        "Original prediction snapshot unchanged",
    )

    check(
        get_latest_demand_prediction(
            ngo_id,
            FORECAST_DATE,
        )["id"]
        == new_result["id"],
        "Latest forecast reflects new prediction",
    )


def verify_access_and_failures(ngo_id, source_ngo):
    section("PROFILE VALIDATION AND FAILURE HANDLING")

    unverified_id = create_test_ngo(
        source_ngo,
        verified=False,
    )

    expect_error(
        ForbiddenError,
        lambda: create_daily_demand(
            unverified_id,
            historical_date(1),
            demand_data(),
        ),
        "Unverified NGO cannot record daily demand",
    )

    expect_error(
        ForbiddenError,
        lambda: predict_ngo_demand_from_history(
            unverified_id,
            FORECAST_DATE,
            is_holiday=False,
        ),
        "Unverified NGO cannot generate forecast",
    )

    expect_error(
        NotFoundError,
        lambda: get_demand_history_status(
            uuid4(),
            FORECAST_DATE,
        ),
        "Missing NGO readiness check rejected",
    )

    check(
        daily_count(unverified_id) == 0,
        "Unverified NGO creates no historical records",
    )

    original_count = prediction_count(ngo_id)

    with patch(
        "app.modules.predictions.demand.get_ngo_demand_predictor",
        side_effect=RuntimeError("Simulated unavailable model"),
    ):
        expect_error(
            ServiceUnavailableError,
            lambda: predict_ngo_demand_from_history(
                ngo_id,
                FORECAST_DATE,
                is_holiday=False,
            ),
            "Unavailable model handled",
        )

    check(
        prediction_count(ngo_id) == original_count,
        "Model failure creates no prediction",
    )

    original_daily_count = daily_count(ngo_id)

    with patch(
        "app.modules.predictions.demand_history.serialize_daily_demand",
        side_effect=RuntimeError("Simulated post-flush failure"),
    ):
        expect_error(
            RuntimeError,
            lambda: create_daily_demand(
                ngo_id,
                historical_date(32),
                demand_data(),
            ),
            "Daily demand post-flush failure handled",
        )

    check(
        daily_count(ngo_id) == original_daily_count,
        "Failed creation rolled back",
    )

    original_record = get_daily_demand(
        ngo_id,
        historical_date(1),
    )

    with patch(
        "app.modules.predictions.demand_history.serialize_daily_demand",
        side_effect=RuntimeError("Simulated update failure"),
    ):
        expect_error(
            RuntimeError,
            lambda: update_daily_demand(
                ngo_id,
                historical_date(1),
                {"actual_meal_demand": 999},
            ),
            "Daily demand update failure handled",
        )

    check(
        get_daily_demand(
            ngo_id,
            historical_date(1),
        )["actual_meal_demand"]
        == original_record["actual_meal_demand"],
        "Failed update rolled back",
    )

    expect_error(
        ValidationError,
        lambda: predict_ngo_demand_from_history(
            ngo_id,
            FORECAST_DATE,
            is_holiday=1,
        ),
        "Invalid forecast holiday type rejected",
    )

    check(
        prediction_count(ngo_id) == original_count,
        "Invalid holiday creates no prediction",
    )

    retry = predict_ngo_demand_from_history(
        ngo_id,
        FORECAST_DATE,
        is_holiday=False,
    )

    check(
        retry["predicted_meal_demand"] >= 0,
        "Successful forecast retry",
    )

    check(
        prediction_count(ngo_id) == original_count + 1,
        "Retry persists exactly one forecast",
    )


def table_count(model):
    return db.session.scalar(select(func.count(model.id)))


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

        original_counts = {
            "daily": table_count(NGODailyDemand),
            "predictions": table_count(DemandPrediction),
            "ngos": table_count(NGOProfile),
            "users": table_count(User),
        }

        print("Actual IST date:", get_local_date())
        print("Verification date:", FORECAST_DATE)
        print("Using synthetic verification fixtures only.")

        try:
            with patch(
                "app.modules.predictions.demand_history.get_local_date",
                return_value=FORECAST_DATE,
            ):
                ngo_id = create_test_ngo(source_ngo)

                second_ngo_id = create_test_ngo(source_ngo)

                verify_empty_history(ngo_id)

                verify_creation(ngo_id)

                verify_input_validation(ngo_id)

                verify_updates(ngo_id)

                verify_history_population(ngo_id)

                verify_retrieval(ngo_id)

                verify_feature_extraction(
                    ngo_id,
                    second_ngo_id,
                )

                verify_leakage_prevention(ngo_id)

                original = verify_automatic_prediction(ngo_id)

                verify_prediction_corrections(
                    ngo_id,
                    original,
                )

                verify_access_and_failures(
                    ngo_id,
                    source_ngo,
                )

        finally:
            verification.cleanup()

        section("ORIGINAL DATABASE PRESERVATION")

        check(
            table_count(NGODailyDemand) == original_counts["daily"],
            "Original daily demand count preserved",
        )

        check(
            table_count(DemandPrediction) == original_counts["predictions"],
            "Original prediction count preserved",
        )

        check(
            table_count(NGOProfile) == original_counts["ngos"],
            "Original NGO count preserved",
        )

        check(
            table_count(User) == original_counts["users"],
            "Original user count preserved",
        )

        db.session.refresh(source_ngo)

        check(
            source_ngo.beneficiary_group == "general",
            "Original Demo NGO category preserved",
        )

    section("NGO DEMAND HISTORY VERIFICATION")

    print(f"Passed: {verification.passed}")
    print(f"Failed: {verification.failed}")
    print(f"Total: {verification.passed + verification.failed}")

    if verification.failed:
        print("STATUS: NGO_DEMAND_HISTORY_FAILED")
        raise SystemExit(1)

    print("STATUS: NGO_DEMAND_HISTORY_VERIFIED")


if __name__ == "__main__":
    main()
