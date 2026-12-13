"""Verify FoodBridge AI NGO demand REST APIs."""

import math
from datetime import timedelta
from unittest.mock import patch
from uuid import UUID, uuid4

from argon2 import PasswordHasher
from flask_jwt_extended import create_access_token
from sqlalchemy import delete, func, select

from app import create_app
from app.extensions import db
from app.models import (
    DemandPrediction,
    NGODailyDemand,
    NGOProfile,
    User,
    UserRole,
)
from app.modules.predictions.demand_history import get_local_date

BASE_URL = "/api/v1/predictions/demand"

passed = 0
failed = 0

temporary_ngo_ids = []
temporary_user_ids = []


# ==========================================
# VERIFICATION HELPERS
# ==========================================


def section(title):
    print(f"\n{title}")
    print("=" * 60)


def check(condition, message):
    global passed, failed

    if condition:
        passed += 1
        print(f"[PASS] {message}")
    else:
        failed += 1
        print(f"[FAIL] {message}")


def count_records(model):
    return db.session.scalar(select(func.count()).select_from(model))


def count_daily(ngo_id):
    return db.session.scalar(
        select(func.count())
        .select_from(NGODailyDemand)
        .where(NGODailyDemand.ngo_id == ngo_id)
    )


def count_predictions(ngo_id):
    return db.session.scalar(
        select(func.count())
        .select_from(DemandPrediction)
        .where(DemandPrediction.ngo_id == ngo_id)
    )


def create_token(user_id):
    return create_access_token(identity=str(user_id))


def request_api(
    client,
    method,
    path,
    *,
    token=None,
    payload=None,
):
    headers = {}

    if token is not None:
        headers["Authorization"] = f"Bearer {token}"

    kwargs = {"headers": headers}

    if payload is not None:
        kwargs["json"] = payload

    try:
        response = client.open(
            BASE_URL + path,
            method=method,
            **kwargs,
        )

        body = response.get_json(silent=True) or {}

        return response.status_code, body

    finally:
        db.session.remove()


def expect_status(
    client,
    method,
    path,
    expected,
    message,
    *,
    token=None,
    payload=None,
):
    status, body = request_api(
        client,
        method,
        path,
        token=token,
        payload=payload,
    )

    check(
        status == expected,
        f"{message} (HTTP {status})",
    )

    if status != expected:
        print("Response:", body)

    return body.get("data") or {}


def daily_payload(demand_date, demand=300):
    return {
        "demand_date": demand_date.isoformat(),
        "actual_meal_demand": demand,
        "planned_beneficiaries": 300,
        "daily_capacity_meals": 500,
        "is_holiday": False,
    }


# ==========================================
# TEMPORARY VERIFICATION FIXTURES
# ==========================================


def create_test_ngo(
    address_id,
    *,
    verified=True,
    beneficiary_group="mixed_community",
):
    suffix = uuid4().hex

    user = User(
        id=uuid4(),
        full_name=f"Demand API Test {suffix[:8]}",
        email=f"demand-api-{suffix}@example.com",
        password_hash=PasswordHasher().hash(uuid4().hex),
        role=UserRole.NGO.value,
        is_active=True,
    )

    db.session.add(user)
    db.session.flush()

    ngo = NGOProfile(
        id=uuid4(),
        user_id=user.id,
        organization_name=f"Test NGO {suffix[:8]}",
        registration_number=f"TEST-{suffix}",
        ngo_type="community_kitchen",
        beneficiary_group=beneficiary_group,
        daily_capacity_meals=500,
        current_beneficiaries=300,
        accepted_food_categories=[
            "vegetarian",
            "vegan",
        ],
        address_id=address_id,
        is_verified=verified,
        is_active=True,
    )

    db.session.add(ngo)
    db.session.flush()

    user_id = user.id
    ngo_id = ngo.id

    temporary_user_ids.append(user_id)
    temporary_ngo_ids.append(ngo_id)

    db.session.commit()

    return ngo_id, create_token(user_id)


def get_role_token(role):
    user = db.session.scalar(
        select(User)
        .where(
            User.role == role.value,
            User.is_active.is_(True),
        )
        .limit(1)
    )

    if user is None:
        raise RuntimeError(f"Active {role.value} user is required.")

    return create_token(user.id)


# ==========================================
# AUTHENTICATION AND ROLE AUTHORIZATION
# ==========================================


def verify_authentication(
    client,
    tokens,
    today,
):
    section("AUTHENTICATION AND RBAC")

    yesterday = today - timedelta(days=1)
    day = yesterday.isoformat()

    endpoints = [
        (
            "POST",
            "/daily",
            daily_payload(yesterday),
        ),
        ("GET", "/daily", None),
        ("GET", f"/daily/{day}", None),
        (
            "PATCH",
            f"/daily/{day}",
            {"actual_meal_demand": 350},
        ),
        ("GET", "/readiness", None),
        (
            "POST",
            "/generate",
            {"is_holiday": False},
        ),
        ("GET", "/latest", None),
        ("GET", "/history", None),
    ]

    for method, path, payload in endpoints:
        expect_status(
            client,
            method,
            path,
            401,
            f"{method} {path} requires JWT",
            payload=payload,
        )

        expect_status(
            client,
            method,
            path,
            401,
            f"{method} {path} rejects invalid JWT",
            token="invalid-token",
            payload=payload,
        )

        for role in ("donor", "volunteer"):
            expect_status(
                client,
                method,
                path,
                403,
                f"{role.upper()} blocked: {method} {path}",
                token=tokens[role],
                payload=payload,
            )

    expect_status(
        client,
        "POST",
        "/daily",
        403,
        "Administrator cannot create daily demand",
        token=tokens["admin"],
        payload=daily_payload(yesterday),
    )

    expect_status(
        client,
        "PATCH",
        f"/daily/{day}",
        403,
        "Administrator cannot correct daily demand",
        token=tokens["admin"],
        payload={"actual_meal_demand": 350},
    )


# ==========================================
# OWNERSHIP AND ADMINISTRATOR ACCESS
# ==========================================


def verify_ownership(
    client,
    ngo_id,
    other_ngo_id,
    tokens,
    today,
):
    section("OWNERSHIP AND ADMIN ACCESS")

    yesterday = today - timedelta(days=1)
    day = yesterday.isoformat()

    endpoints = [
        (
            "POST",
            "/daily",
            daily_payload(yesterday),
        ),
        ("GET", "/daily", None),
        ("GET", f"/daily/{day}", None),
        (
            "PATCH",
            f"/daily/{day}",
            {"actual_meal_demand": 350},
        ),
        ("GET", "/readiness", None),
        (
            "POST",
            "/generate",
            {"is_holiday": False},
        ),
        ("GET", "/latest", None),
        ("GET", "/history", None),
    ]

    for method, path, payload in endpoints:
        expect_status(
            client,
            method,
            f"{path}?ngo_id={other_ngo_id}",
            404,
            f"Cross-NGO access blocked: {method} {path}",
            token=tokens["ngo"],
            payload=payload,
        )

    check(
        count_daily(ngo_id) == 0,
        "Unauthorized requests create no own records",
    )

    check(
        count_daily(other_ngo_id) == 0,
        "Unauthorized requests create no foreign records",
    )

    check(
        count_predictions(other_ngo_id) == 0,
        "Unauthorized requests create no foreign predictions",
    )

    for path in (
        "/daily",
        "/readiness",
        "/latest",
        "/history",
        f"/daily/{day}",
    ):
        expect_status(
            client,
            "GET",
            path,
            422,
            f"Administrator requires NGO ID: {path}",
            token=tokens["admin"],
        )

    expect_status(
        client,
        "POST",
        "/generate",
        422,
        "Administrator forecast requires NGO ID",
        token=tokens["admin"],
        payload={"is_holiday": False},
    )

    for path in (
        "/daily",
        "/readiness",
        "/history",
    ):
        expect_status(
            client,
            "GET",
            f"{path}?ngo_id={ngo_id}",
            200,
            f"Administrator can access {path}",
            token=tokens["admin"],
        )

    expect_status(
        client,
        "GET",
        f"/daily?ngo_id={uuid4()}",
        404,
        "Administrator cannot access nonexistent NGO",
        token=tokens["admin"],
    )

    expect_status(
        client,
        "GET",
        "/daily?ngo_id=invalid-uuid",
        422,
        "Invalid NGO UUID rejected",
        token=tokens["admin"],
    )


# ==========================================
# EMPTY HISTORY AND READINESS
# ==========================================


def verify_empty_history(
    client,
    ngo_id,
    token,
):
    section("EMPTY HISTORY AND READINESS")

    result = expect_status(
        client,
        "GET",
        "/daily",
        200,
        "Empty daily history accessible",
        token=token,
    )

    check(
        result.get("records") == [],
        "Empty history returns empty records",
    )

    check(
        result.get("pagination", {}).get("total") == 0,
        "Empty history total is zero",
    )

    result = expect_status(
        client,
        "GET",
        "/readiness",
        200,
        "Empty readiness accessible",
        token=token,
    )

    check(
        result.get("required_days") == 30,
        "Thirty historical days required",
    )

    check(
        result.get("available_days") == 0,
        "No historical days available",
    )

    check(
        result.get("missing_days") == 30,
        "Thirty missing days identified",
    )

    check(
        result.get("history_complete") is False,
        "Empty history incomplete",
    )

    check(
        result.get("history_ready_for_forecast") is False,
        "Empty history not ready",
    )

    expect_status(
        client,
        "POST",
        "/generate",
        409,
        "Forecast blocked without history",
        token=token,
        payload={"is_holiday": False},
    )

    expect_status(
        client,
        "GET",
        "/latest",
        404,
        "Latest forecast unavailable",
        token=token,
    )

    result = expect_status(
        client,
        "GET",
        "/history",
        200,
        "Empty forecast history accessible",
        token=token,
    )

    check(
        result.get("predictions") == [],
        "Empty forecast history returns empty list",
    )

    check(
        count_predictions(ngo_id) == 0,
        "Incomplete history creates no forecasts",
    )


# ==========================================
# DAILY DEMAND CREATION AND VALIDATION
# ==========================================


def verify_daily_creation(
    client,
    ngo_id,
    token,
    today,
):
    section("DAILY DEMAND CREATION")

    yesterday = today - timedelta(days=1)
    payload = daily_payload(yesterday, 390)

    result = expect_status(
        client,
        "POST",
        "/daily",
        201,
        "Daily demand created",
        token=token,
        payload=payload,
    )

    check(
        result.get("ngo_id") == str(ngo_id),
        "Correct NGO identifier",
    )

    for key, value in payload.items():
        check(
            result.get(key) == value,
            f"Correct response field: {key}",
        )

    check(
        count_daily(ngo_id) == 1,
        "Daily record persisted",
    )

    record_id = result.get("id")

    result = expect_status(
        client,
        "GET",
        f"/daily/{yesterday.isoformat()}",
        200,
        "Daily record retrieved",
        token=token,
    )

    check(
        result.get("id") == record_id,
        "Retrieved record identifier matches",
    )

    expect_status(
        client,
        "POST",
        "/daily",
        409,
        "Duplicate daily record rejected",
        token=token,
        payload=payload,
    )

    check(
        count_daily(ngo_id) == 1,
        "Duplicate creates no additional record",
    )

    section("STRICT REQUEST VALIDATION")

    valid = daily_payload(today - timedelta(days=2))

    invalid_values = {
        "actual_meal_demand": [
            -1,
            True,
            12.5,
            "300",
            None,
            2147483648,
        ],
        "planned_beneficiaries": [
            -1,
            False,
            10.5,
            "300",
        ],
        "daily_capacity_meals": [
            -1,
            True,
            "500",
            2147483648,
        ],
        "is_holiday": [
            1,
            0,
            "true",
            "false",
            None,
        ],
        "demand_date": [
            "invalid-date",
            "2026-02-30",
            today.isoformat(),
            (today + timedelta(days=1)).isoformat(),
        ],
    }

    for field, values in invalid_values.items():
        for value in values:
            invalid = {
                **valid,
                field: value,
            }

            expect_status(
                client,
                "POST",
                "/daily",
                422,
                f"Invalid {field}: {value!r}",
                token=token,
                payload=invalid,
            )

    for field in valid:
        invalid = dict(valid)
        invalid.pop(field)

        expect_status(
            client,
            "POST",
            "/daily",
            422,
            f"Missing required field: {field}",
            token=token,
            payload=invalid,
        )

    expect_status(
        client,
        "POST",
        "/daily",
        422,
        "Unknown request field rejected",
        token=token,
        payload={
            **valid,
            "unknown_field": 100,
        },
    )

    expect_status(
        client,
        "POST",
        "/daily",
        422,
        "Non-object JSON rejected",
        token=token,
        payload=[],
    )

    check(
        count_daily(ngo_id) == 1,
        "Invalid requests persist no additional records",
    )


# ==========================================
# DAILY DEMAND CORRECTIONS
# ==========================================


def verify_daily_corrections(
    client,
    ngo_id,
    token,
    today,
):
    section("DAILY DEMAND CORRECTIONS")

    yesterday = today - timedelta(days=1)
    path = f"/daily/{yesterday.isoformat()}"

    result = expect_status(
        client,
        "PATCH",
        path,
        200,
        "Partial correction successful",
        token=token,
        payload={
            "actual_meal_demand": 420,
        },
    )

    check(
        result.get("actual_meal_demand") == 420,
        "Actual demand corrected",
    )

    check(
        result.get("planned_beneficiaries") == 300,
        "Unchanged beneficiaries preserved",
    )

    check(
        result.get("daily_capacity_meals") == 500,
        "Unchanged capacity preserved",
    )

    check(
        count_daily(ngo_id) == 1,
        "Correction creates no duplicate",
    )

    for invalid in (
        {},
        [],
        {"actual_meal_demand": -1},
        {"actual_meal_demand": True},
        {"is_holiday": "false"},
        {"unknown_field": 100},
        {"demand_date": yesterday.isoformat()},
    ):
        expect_status(
            client,
            "PATCH",
            path,
            422,
            f"Invalid correction rejected: {invalid}",
            token=token,
            payload=invalid,
        )

    result = expect_status(
        client,
        "GET",
        path,
        200,
        "Corrected record remains accessible",
        token=token,
    )

    check(
        result.get("actual_meal_demand") == 420,
        "Invalid corrections preserve valid demand",
    )

    expect_status(
        client,
        "PATCH",
        f"/daily/{(today - timedelta(days=2)).isoformat()}",
        404,
        "Missing record correction rejected",
        token=token,
        payload={"actual_meal_demand": 100},
    )

    expect_status(
        client,
        "GET",
        "/daily/invalid-date",
        422,
        "Invalid path date rejected",
        token=token,
    )

    expect_status(
        client,
        "GET",
        "/daily/20261210",
        422,
        "Nonstandard path date rejected",
        token=token,
    )

    expect_status(
        client,
        "PATCH",
        path,
        200,
        "Original fixture value restored",
        token=token,
        payload={"actual_meal_demand": 390},
    )


# ==========================================
# HISTORICAL WINDOW POPULATION
# ==========================================


def verify_history_population(
    client,
    ngo_id,
    token,
    today,
):
    section("HISTORICAL WINDOW POPULATION")

    missing_date = today - timedelta(days=15)

    for offset in range(30, 1, -1):
        demand_date = today - timedelta(days=offset)

        if demand_date == missing_date:
            continue

        demand = 400 - offset * 10

        expect_status(
            client,
            "POST",
            "/daily",
            201,
            f"Daily history created: {demand_date}",
            token=token,
            payload=daily_payload(
                demand_date,
                demand,
            ),
        )

    check(
        count_daily(ngo_id) == 29,
        "Twenty-nine historical records persisted",
    )

    result = expect_status(
        client,
        "GET",
        "/readiness",
        200,
        "Partial readiness retrieved",
        token=token,
    )

    check(
        result.get("available_days") == 29,
        "Twenty-nine available days",
    )

    check(
        result.get("missing_dates") == [missing_date.isoformat()],
        "Exact missing calendar date identified",
    )

    check(
        result.get("history_ready_for_forecast") is False,
        "History gap prevents forecast readiness",
    )

    expect_status(
        client,
        "POST",
        "/generate",
        409,
        "Incomplete window blocks inference",
        token=token,
        payload={"is_holiday": False},
    )

    expect_status(
        client,
        "POST",
        "/daily",
        201,
        "Missing historical record created",
        token=token,
        payload=daily_payload(
            missing_date,
            250,
        ),
    )

    result = expect_status(
        client,
        "GET",
        "/readiness",
        200,
        "Complete readiness retrieved",
        token=token,
    )

    check(
        result.get("available_days") == 30,
        "Thirty available historical days",
    )

    check(
        result.get("missing_days") == 0,
        "No missing historical days",
    )

    check(
        result.get("history_complete") is True,
        "Historical window complete",
    )

    check(
        result.get("operational_date_valid") is True,
        "Current operational date valid",
    )

    check(
        result.get("history_ready_for_forecast") is True,
        "NGO historical readiness confirmed",
    )

    check(
        count_daily(ngo_id) == 30,
        "Exactly thirty daily records persisted",
    )


# ==========================================
# DAILY HISTORY PAGINATION AND FILTERING
# ==========================================


def verify_pagination(
    client,
    token,
    today,
):
    section("DAILY HISTORY PAGINATION")

    first = expect_status(
        client,
        "GET",
        "/daily?page=1&per_page=10",
        200,
        "First history page retrieved",
        token=token,
    )

    second = expect_status(
        client,
        "GET",
        "/daily?page=2&per_page=10",
        200,
        "Second history page retrieved",
        token=token,
    )

    first_records = first.get("records", [])
    second_records = second.get("records", [])

    check(
        len(first_records) == 10,
        "First page contains ten records",
    )

    check(
        len(second_records) == 10,
        "Second page contains ten records",
    )

    pagination = first.get("pagination", {})

    check(
        pagination.get("total") == 30,
        "Correct total record count",
    )

    check(
        pagination.get("total_pages") == 3,
        "Correct total page count",
    )

    check(
        pagination.get("has_next") is True,
        "Next page available",
    )

    check(
        second.get("pagination", {}).get("has_previous") is True,
        "Previous page available",
    )

    first_ids = {record["id"] for record in first_records}

    second_ids = {record["id"] for record in second_records}

    check(
        first_ids.isdisjoint(second_ids),
        "Pagination contains no duplicate records",
    )

    dates = [record["demand_date"] for record in first_records]

    check(
        dates == sorted(dates, reverse=True),
        "Daily history ordered newest first",
    )

    result = expect_status(
        client,
        "GET",
        "/daily?page=4&per_page=10",
        200,
        "Out-of-range page accessible",
        token=token,
    )

    check(
        result.get("records") == [],
        "Out-of-range page returns empty records",
    )

    start = today - timedelta(days=7)
    end = today - timedelta(days=1)

    result = expect_status(
        client,
        "GET",
        f"/daily?start_date={start}&end_date={end}",
        200,
        "Seven-day date filter successful",
        token=token,
    )

    check(
        len(result.get("records", [])) == 7,
        "Inclusive date filtering returns seven records",
    )

    check(
        result.get("pagination", {}).get("total") == 7,
        "Filtered pagination total correct",
    )

    for query in (
        "page=0",
        "page=-1",
        "page=abc",
        "per_page=0",
        "per_page=101",
        "unknown=value",
        "page=1&page=2",
        "start_date=invalid",
        f"start_date={end}&end_date={start}",
    ):
        expect_status(
            client,
            "GET",
            f"/daily?{query}",
            422,
            f"Invalid query rejected: {query}",
            token=token,
        )


# ==========================================
# FORECAST GENERATION AND PERSISTENCE
# ==========================================


def verify_forecast(
    client,
    ngo_id,
    tokens,
    today,
):
    section("AUTOMATIC FORECAST GENERATION")

    token = tokens["ngo"]

    for payload in (
        {},
        {"is_holiday": 1},
        {"is_holiday": "false"},
        {"is_holiday": None},
        {
            "is_holiday": False,
            "forecast_date": (today + timedelta(days=1)).isoformat(),
        },
        {
            "is_holiday": False,
            "forecast_date": (today - timedelta(days=1)).isoformat(),
        },
        {
            "is_holiday": False,
            "previous_day_demand": 300,
        },
    ):
        expect_status(
            client,
            "POST",
            "/generate",
            422,
            f"Invalid forecast request rejected: {payload}",
            token=token,
            payload=payload,
        )

    expect_status(
        client,
        "GET",
        "/readiness?forecast_date=0001-01-01",
        422,
        "Historical date underflow prevented",
        token=token,
    )

    check(
        count_predictions(ngo_id) == 0,
        "Invalid forecasts persist no records",
    )

    result = expect_status(
        client,
        "POST",
        "/generate",
        201,
        "Automatic forecast generated",
        token=token,
        payload={"is_holiday": False},
    )

    prediction_id = result.get("id")
    features = result.get("input_features", {})
    prediction = result.get("predicted_meal_demand")

    check(
        result.get("ngo_id") == str(ngo_id),
        "Forecast belongs to authenticated NGO",
    )

    check(
        result.get("forecast_date") == today.isoformat(),
        "Current IST forecast date selected",
    )

    check(
        result.get("model_version") == "foodbridge_ngo_demand_v1",
        "Correct model version",
    )

    check(
        result.get("forecast_horizon_days") == 1,
        "Correct forecast horizon",
    )

    check(
        isinstance(prediction, (int, float))
        and math.isfinite(prediction)
        and prediction >= 0,
        "Forecast is finite and non-negative",
    )

    check(
        len(features) == 12,
        "Exactly twelve model input features",
    )

    check(
        features.get("previous_day_demand") == 390,
        "Correct previous-day demand",
    )

    check(
        features.get("previous_week_avg_demand") == 360.0,
        "Correct weekly average demand",
    )

    check(
        features.get("previous_month_avg_demand") == 245.0,
        "Correct monthly average demand",
    )

    check(
        features.get("daily_capacity_meals") == 500,
        "Profile capacity used automatically",
    )

    check(
        features.get("current_beneficiaries") == 300,
        "Profile beneficiaries used automatically",
    )

    check(
        features.get("is_holiday") == 0,
        "Holiday feature encoded correctly",
    )

    check(
        count_predictions(ngo_id) == 1,
        "Forecast persisted",
    )

    if prediction_id:
        record = db.session.get(
            DemandPrediction,
            UUID(prediction_id),
        )

        check(
            record is not None,
            "Forecast database record exists",
        )

        check(
            record is not None and record.input_features == features,
            "Persisted feature snapshot matches response",
        )

    print(f"Predicted meal demand: {prediction}")

    latest = expect_status(
        client,
        "GET",
        "/latest",
        200,
        "Latest forecast retrieved",
        token=token,
    )

    check(
        latest.get("id") == prediction_id,
        "Latest forecast identifier matches",
    )

    expect_status(
        client,
        "GET",
        f"/latest?ngo_id={ngo_id}",
        200,
        "Administrator can retrieve latest forecast",
        token=tokens["admin"],
    )

    expect_status(
        client,
        "GET",
        f"/daily/{(today - timedelta(days=1)).isoformat()}?ngo_id={ngo_id}",
        200,
        "Administrator can retrieve daily demand detail",
        token=tokens["admin"],
    )

    return result


# ==========================================
# FORECAST SNAPSHOTS AND HISTORY
# ==========================================


def verify_forecast_history(
    client,
    ngo_id,
    tokens,
    today,
    original,
):
    section("FORECAST SNAPSHOTS AND HISTORY")

    token = tokens["ngo"]
    yesterday = today - timedelta(days=1)

    expect_status(
        client,
        "PATCH",
        f"/daily/{yesterday.isoformat()}",
        200,
        "Historical demand corrected after forecast",
        token=token,
        payload={"actual_meal_demand": 420},
    )

    updated = expect_status(
        client,
        "POST",
        f"/generate?ngo_id={ngo_id}",
        201,
        "Administrator generates updated forecast",
        token=tokens["admin"],
        payload={"is_holiday": True},
    )

    check(
        updated.get("id") != original.get("id"),
        "New forecast creates independent snapshot",
    )

    features = updated.get("input_features", {})

    check(
        features.get("previous_day_demand") == 420,
        "Updated forecast uses corrected demand",
    )

    check(
        features.get("previous_week_avg_demand") == 364.29,
        "Updated weekly average correct",
    )

    check(
        features.get("previous_month_avg_demand") == 246.0,
        "Updated monthly average correct",
    )

    check(
        features.get("is_holiday") == 1,
        "Updated holiday feature correct",
    )

    check(
        count_predictions(ngo_id) == 2,
        "Both prediction snapshots preserved",
    )

    history = expect_status(
        client,
        "GET",
        "/history",
        200,
        "Forecast history retrieved",
        token=token,
    )

    predictions = history.get("predictions", [])

    check(
        len(predictions) == 2,
        "Two historical forecasts returned",
    )

    check(
        bool(predictions) and predictions[0]["id"] == updated.get("id"),
        "Newest forecast returned first",
    )

    old_records = [
        record for record in predictions if record["id"] == original.get("id")
    ]

    check(
        len(old_records) == 1
        and old_records[0]["input_features"] == original.get("input_features"),
        "Original feature snapshot unchanged",
    )

    first = expect_status(
        client,
        "GET",
        "/history?page=1&per_page=1",
        200,
        "First forecast history page retrieved",
        token=token,
    )

    second = expect_status(
        client,
        "GET",
        "/history?page=2&per_page=1",
        200,
        "Second forecast history page retrieved",
        token=token,
    )

    check(
        len(first.get("predictions", [])) == 1
        and len(second.get("predictions", [])) == 1,
        "Forecast pagination respected",
    )

    check(
        first.get("pagination", {}).get("total_pages") == 2,
        "Forecast total pages correct",
    )

    result = expect_status(
        client,
        "GET",
        f"/history?forecast_date={today.isoformat()}",
        200,
        "Forecast date filtering successful",
        token=token,
    )

    check(
        len(result.get("predictions", [])) == 2,
        "Both same-date forecasts returned",
    )

    result = expect_status(
        client,
        "GET",
        f"/history?forecast_date={yesterday.isoformat()}",
        200,
        "Missing forecast date history accessible",
        token=token,
    )

    check(
        result.get("predictions") == [],
        "Missing date returns empty prediction history",
    )

    expect_status(
        client,
        "GET",
        f"/latest?forecast_date={yesterday.isoformat()}",
        404,
        "Missing latest forecast date rejected",
        token=token,
    )

    for query in (
        "page=0",
        "per_page=101",
        "forecast_date=invalid",
        "unknown=value",
        "page=1&page=2",
    ):
        expect_status(
            client,
            "GET",
            f"/history?{query}",
            422,
            f"Invalid forecast history query: {query}",
            token=token,
        )


# ==========================================
# PROFILE VALIDATION AND DATA ISOLATION
# ==========================================


def verify_profile_validation(
    client,
    other_ngo_id,
    unverified_ngo_id,
    tokens,
    today,
):
    section("PROFILE VALIDATION AND DATA ISOLATION")

    yesterday = today - timedelta(days=1)

    for method, path, payload in (
        (
            "POST",
            "/daily",
            daily_payload(yesterday),
        ),
        ("GET", "/daily", None),
        ("GET", "/readiness", None),
        (
            "POST",
            "/generate",
            {"is_holiday": False},
        ),
        ("GET", "/latest", None),
        ("GET", "/history", None),
    ):
        expect_status(
            client,
            method,
            path,
            403,
            f"Unverified NGO blocked: {method} {path}",
            token=tokens["unverified"],
            payload=payload,
        )

    check(
        count_daily(unverified_ngo_id) == 0,
        "Unverified NGO creates no daily records",
    )

    check(
        count_predictions(unverified_ngo_id) == 0,
        "Unverified NGO creates no predictions",
    )

    result = expect_status(
        client,
        "GET",
        "/readiness",
        200,
        "Second NGO readiness retrieved",
        token=tokens["other"],
    )

    check(
        result.get("available_days") == 0,
        "First NGO history does not contaminate second NGO",
    )

    expect_status(
        client,
        "POST",
        "/daily",
        201,
        "Second NGO creates independent daily record",
        token=tokens["other"],
        payload=daily_payload(yesterday, 900),
    )

    check(
        count_daily(other_ngo_id) == 1,
        "Second NGO daily record persisted independently",
    )

    result = expect_status(
        client,
        "GET",
        f"/daily/{yesterday.isoformat()}",
        200,
        "Second NGO retrieves own record",
        token=tokens["other"],
    )

    check(
        result.get("actual_meal_demand") == 900,
        "Second NGO receives correct independent demand",
    )

    result = expect_status(
        client,
        "GET",
        f"/daily/{yesterday.isoformat()}",
        200,
        "First NGO retrieves own record",
        token=tokens["ngo"],
    )

    check(
        result.get("actual_meal_demand") == 420,
        "First NGO historical demand remains independent",
    )


# ==========================================
# FAILURE HANDLING AND TRANSACTIONS
# ==========================================


def verify_failure_handling(
    client,
    ngo_id,
    token,
    today,
):
    section("FAILURE HANDLING AND ATOMICITY")

    original_count = count_predictions(ngo_id)

    with patch(
        "app.modules.predictions.demand.get_ngo_demand_predictor",
        side_effect=RuntimeError("Simulated model failure"),
    ):
        expect_status(
            client,
            "POST",
            "/generate",
            503,
            "Unavailable model returns HTTP 503",
            token=token,
            payload={"is_holiday": False},
        )

    check(
        count_predictions(ngo_id) == original_count,
        "Model failure creates no prediction",
    )

    with patch(
        "app.modules.predictions.demand.serialize_demand_prediction",
        side_effect=RuntimeError("Simulated post-flush failure"),
    ):
        expect_status(
            client,
            "POST",
            "/generate",
            500,
            "Post-flush failure handled",
            token=token,
            payload={"is_holiday": False},
        )

    check(
        count_predictions(ngo_id) == original_count,
        "Failed forecast transaction rolled back",
    )

    original_daily_count = count_daily(ngo_id)

    with patch(
        "app.modules.predictions.demand_history.serialize_daily_demand",
        side_effect=RuntimeError("Simulated daily record failure"),
    ):
        expect_status(
            client,
            "POST",
            "/daily",
            500,
            "Daily record failure handled",
            token=token,
            payload=daily_payload(today - timedelta(days=31)),
        )

    check(
        count_daily(ngo_id) == original_daily_count,
        "Failed daily record transaction rolled back",
    )

    yesterday = today - timedelta(days=1)
    path = f"/daily/{yesterday.isoformat()}"

    with patch(
        "app.modules.predictions.demand_history.serialize_daily_demand",
        side_effect=RuntimeError("Simulated update failure"),
    ):
        expect_status(
            client,
            "PATCH",
            path,
            500,
            "Daily correction failure handled",
            token=token,
            payload={"actual_meal_demand": 999},
        )

    result = expect_status(
        client,
        "GET",
        path,
        200,
        "Daily record accessible after failed update",
        token=token,
    )

    check(
        result.get("actual_meal_demand") == 420,
        "Failed correction rolled back",
    )

    expect_status(
        client,
        "POST",
        "/generate",
        201,
        "Successful forecast retry after failures",
        token=token,
        payload={"is_holiday": False},
    )

    check(
        count_predictions(ngo_id) == original_count + 1,
        "Retry persists exactly one forecast",
    )


# ==========================================
# CLEANUP
# ==========================================


def cleanup():
    section("CLEANUP")

    db.session.rollback()

    if temporary_ngo_ids:
        db.session.execute(
            delete(DemandPrediction).where(
                DemandPrediction.ngo_id.in_(temporary_ngo_ids)
            )
        )

        db.session.execute(
            delete(NGODailyDemand).where(NGODailyDemand.ngo_id.in_(temporary_ngo_ids))
        )

        db.session.execute(
            delete(NGOProfile).where(NGOProfile.id.in_(temporary_ngo_ids))
        )

    if temporary_user_ids:
        db.session.execute(delete(User).where(User.id.in_(temporary_user_ids)))

    db.session.commit()

    for ngo_id in temporary_ngo_ids:
        check(
            count_predictions(ngo_id) == 0,
            f"Temporary predictions removed: {ngo_id}",
        )

        check(
            count_daily(ngo_id) == 0,
            f"Temporary daily records removed: {ngo_id}",
        )

        check(
            db.session.get(NGOProfile, ngo_id) is None,
            f"Temporary NGO removed: {ngo_id}",
        )

    for user_id in temporary_user_ids:
        check(
            db.session.get(User, user_id) is None,
            f"Temporary user removed: {user_id}",
        )

    print(f"Temporary NGOs cleaned: {len(temporary_ngo_ids)}")

    print(f"Temporary users cleaned: {len(temporary_user_ids)}")


# ==========================================
# MAIN VERIFICATION
# ==========================================


def main():
    app = create_app()

    app.config.update(
        RATELIMIT_ENABLED=False,
        PROPAGATE_EXCEPTIONS=False,
    )

    with app.app_context():
        today = get_local_date()

        print(f"Actual IST date: {today}")
        print("Using temporary synthetic fixtures only.")

        original_counts = {
            User: count_records(User),
            NGOProfile: count_records(NGOProfile),
            NGODailyDemand: count_records(NGODailyDemand),
            DemandPrediction: count_records(DemandPrediction),
        }

        demo_ngo = db.session.scalar(
            select(NGOProfile)
            .join(User, User.id == NGOProfile.user_id)
            .where(User.email == "ngo@foodbridge.example")
        )

        if demo_ngo is None or demo_ngo.address_id is None:
            raise RuntimeError("Demo NGO with an address is required.")

        demo_id = demo_ngo.id
        address_id = demo_ngo.address_id
        original_category = demo_ngo.beneficiary_group

        try:
            ngo_id, ngo_token = create_test_ngo(address_id)

            other_ngo_id, other_token = create_test_ngo(address_id)

            unverified_id, unverified_token = create_test_ngo(
                address_id,
                verified=False,
            )

            tokens = {
                "ngo": ngo_token,
                "other": other_token,
                "unverified": unverified_token,
                "admin": get_role_token(UserRole.ADMIN),
                "donor": get_role_token(UserRole.DONOR),
                "volunteer": get_role_token(UserRole.VOLUNTEER),
            }

            db.session.remove()

            client = app.test_client()

            verify_authentication(
                client,
                tokens,
                today,
            )

            verify_ownership(
                client,
                ngo_id,
                other_ngo_id,
                tokens,
                today,
            )

            verify_empty_history(
                client,
                ngo_id,
                ngo_token,
            )

            verify_daily_creation(
                client,
                ngo_id,
                ngo_token,
                today,
            )

            verify_daily_corrections(
                client,
                ngo_id,
                ngo_token,
                today,
            )

            verify_history_population(
                client,
                ngo_id,
                ngo_token,
                today,
            )

            verify_pagination(
                client,
                ngo_token,
                today,
            )

            original = verify_forecast(
                client,
                ngo_id,
                tokens,
                today,
            )

            verify_forecast_history(
                client,
                ngo_id,
                tokens,
                today,
                original,
            )

            verify_profile_validation(
                client,
                other_ngo_id,
                unverified_id,
                tokens,
                today,
            )

            verify_failure_handling(
                client,
                ngo_id,
                ngo_token,
                today,
            )

        finally:
            cleanup()

            section("ORIGINAL DATABASE PRESERVATION")

            for model, original_count in original_counts.items():
                check(
                    count_records(model) == original_count,
                    f"Original {model.__tablename__} count preserved",
                )

            demo = db.session.get(
                NGOProfile,
                demo_id,
            )

            check(
                demo is not None and demo.beneficiary_group == original_category,
                "Original Demo NGO category preserved",
            )

    section("NGO DEMAND API VERIFICATION")

    print(f"Passed: {passed}")
    print(f"Failed: {failed}")
    print(f"Total: {passed + failed}")

    if failed:
        print("STATUS: NGO_DEMAND_API_FAILED")
        raise SystemExit(1)

    print("STATUS: NGO_DEMAND_API_VERIFIED")


if __name__ == "__main__":
    main()
