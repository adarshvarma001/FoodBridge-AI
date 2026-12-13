"""Functional verification of donation urgency integration."""

import math
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

from sqlalchemy import func, select

from app import create_app
from app.core.exceptions import (
    ConflictError,
    NotFoundError,
    ServiceUnavailableError,
)
from app.extensions import db
from app.ml.features import extract_urgency_features
from app.ml.loader import get_urgency_predictor
from app.models import (
    Donation,
    DonationItem,
    DonorProfile,
    UrgencyPrediction,
)
from app.modules.predictions.urgency import (
    aggregate_urgency_results,
    get_donation_urgency_history,
    predict_donation_urgency,
)

passed = 0
failed = 0

temporary_ids = []


def check(condition, message):
    global passed, failed

    if condition:
        passed += 1
        print(f"[PASS] {message}")
    else:
        failed += 1
        print(f"[FAIL] {message}")


def expect_error(function, exception_type, message):
    try:
        function()

    except exception_type:
        check(True, message)

    else:
        check(False, message)


def create_test_donation(
    donor,
    *,
    item_count=1,
    status="CREATED",
    remaining_hours=5,
    pickup_hours=2,
    expired_item=False,
):
    now = datetime.now(UTC)

    donation = Donation(
        id=uuid4(),
        donor_id=donor.id,
        pickup_address_id=donor.address_id,
        status=status,
        pickup_deadline=now + timedelta(hours=pickup_hours),
        notes="Temporary urgency integration verification",
    )

    for index in range(item_count):
        usable_until = now + timedelta(
            hours=remaining_hours
        )

        if expired_item and index == item_count - 1:
            usable_until = now - timedelta(minutes=15)

        item = DonationItem(
            food_type="rice_based",
            food_category="vegetarian",
            quantity_kg=Decimal("15.00"),
            meal_count=50,
            prepared_at=now - timedelta(hours=2),
            usable_until=usable_until,
            storage_condition="insulated",
            packaging_type="covered_container",
        )

        donation.items.append(item)

    donation_id = donation.id

    temporary_ids.append(donation_id)

    db.session.add(donation)
    db.session.commit()

    return donation_id


def prediction_count(donation_id):
    statement = (
        select(func.count(UrgencyPrediction.id))
        .join(
            DonationItem,
            UrgencyPrediction.donation_item_id
            == DonationItem.id,
        )
        .where(
            DonationItem.donation_id == donation_id
        )
    )

    return db.session.scalar(statement)


def verify_features():
    print("\nFEATURE EXTRACTION")
    print("=" * 50)

    now = datetime(
        2026, 12, 11, 8, 30, tzinfo=UTC
    )

    donation = Donation(
        pickup_deadline=now + timedelta(hours=2)
    )

    item = DonationItem(
        food_type="rice_based",
        food_category="vegetarian",
        quantity_kg=Decimal("15.00"),
        meal_count=50,
        prepared_at=now - timedelta(hours=2),
        usable_until=now + timedelta(hours=5),
        storage_condition="insulated",
        packaging_type="covered_container",
    )

    features = extract_urgency_features(
        donation,
        item,
        now=now,
    )

    predictor = get_urgency_predictor()

    check(
        len(features) == 10,
        "Exactly ten features extracted",
    )

    check(
        list(features) == list(predictor.features),
        "Feature order matches trained model",
    )

    check(
        features["food_type"] == "rice_based",
        "Food type extracted",
    )

    check(
        features["food_category"] == "vegetarian",
        "Food category extracted",
    )

    check(
        features["quantity_kg"] == 15.0,
        "Quantity converted to float",
    )

    check(
        features["meal_count"] == 50,
        "Meal count extracted",
    )

    check(
        features["food_age_hours"] == 2.0,
        "Food age calculated correctly",
    )

    check(
        features["remaining_usable_hours"] == 5.0,
        "Remaining usable hours calculated",
    )

    check(
        features["pickup_deadline_hours"] == 2.0,
        "Pickup window calculated",
    )

    check(
        features["storage_condition"] == "insulated",
        "Storage condition extracted",
    )

    check(
        features["packaging_type"] == "covered_container",
        "Packaging type extracted",
    )

    check(
        features["preparation_hour"] == 12,
        "Preparation hour converted to IST",
    )

    result = predictor.predict(features)

    check(
        result["urgency_level"] == "MEDIUM",
        "Reference urgency prediction reproduced",
    )

    check(
        math.isclose(
            result["confidence"],
            0.657736,
            abs_tol=0.000001,
        ),
        "Reference confidence reproduced",
    )

    expect_error(
        lambda: extract_urgency_features(
            donation,
            item,
            now=datetime(2026, 12, 11, 8, 30),
        ),
        ValueError,
        "Naive reference timestamp rejected",
    )


def verify_single_item(donor):
    print("\nSINGLE ITEM PREDICTION")
    print("=" * 50)

    donation_id = create_test_donation(donor)

    result = predict_donation_urgency(donation_id)

    summary = result["summary"]
    item = result["items"][0]

    check(
        result["donation_id"] == str(donation_id),
        "Correct donation identifier",
    )

    check(
        summary["eligibility_status"] == "ELIGIBLE",
        "Donation eligible",
    )

    check(
        summary["total_items"] == 1,
        "Single item processed",
    )

    check(
        item["urgency_level"] in {
            "HIGH", "MEDIUM", "LOW"
        },
        "Valid urgency classification",
    )

    check(
        0 <= item["confidence"] <= 1,
        "Valid confidence",
    )

    check(
        math.isclose(
            sum(item["probabilities"].values()),
            1.0,
            abs_tol=0.00001,
        ),
        "Class probabilities sum to one",
    )

    check(
        len(item["input_features"]) == 10,
        "Complete feature snapshot persisted",
    )

    check(
        item["model_version"]
        == "foodbridge_urgency_v1_scaled",
        "Correct model version",
    )

    check(
        prediction_count(donation_id) == 1,
        "Prediction persisted in PostgreSQL",
    )

    check(
        db.session.get(Donation, donation_id).status
        == "CREATED",
        "Donation status remains unchanged",
    )

    history = get_donation_urgency_history(
        donation_id
    )

    check(
        len(history) == 1,
        "Prediction history retrieved",
    )

    check(
        history[0]["id"] == item["id"],
        "Persisted prediction identifier matches",
    )

    second = predict_donation_urgency(donation_id)

    check(
        second["items"][0]["id"] != item["id"],
        "Repeated prediction creates new record",
    )

    check(
        prediction_count(donation_id) == 2,
        "Historical predictions preserved",
    )

    history = get_donation_urgency_history(
        donation_id
    )

    check(
        history[0]["id"] == second["items"][0]["id"],
        "Latest prediction returned first",
    )


def verify_multiple_items(donor):
    print("\nMULTIPLE ITEM PREDICTION")
    print("=" * 50)

    donation_id = create_test_donation(
        donor,
        item_count=3,
    )

    result = predict_donation_urgency(donation_id)

    summary = result["summary"]
    items = result["items"]

    check(
        len(items) == 3,
        "Three individual predictions generated",
    )

    check(
        summary["total_items"] == 3,
        "Correct aggregate item count",
    )

    check(
        summary["eligible_items"] == 3,
        "All three items eligible",
    )

    check(
        prediction_count(donation_id) == 3,
        "All item predictions persisted",
    )

    check(
        len({
            item["donation_item_id"]
            for item in items
        }) == 3,
        "Predictions linked to distinct food items",
    )

    check(
        len({
            item["predicted_at"]
            for item in items
        }) == 1,
        "Shared prediction timestamp",
    )

    priority = {
        "LOW": 1,
        "MEDIUM": 2,
        "HIGH": 3,
    }

    expected = max(
        (
            item["urgency_level"]
            for item in items
        ),
        key=priority.__getitem__,
    )

    check(
        summary["urgency_level"] == expected,
        "Highest urgency correctly aggregated",
    )


def verify_eligibility(donor):
    print("\nELIGIBILITY AND EXPIRY")
    print("=" * 50)

    review_id = create_test_donation(
        donor,
        remaining_hours=1,
        pickup_hours=0.8,
    )

    result = predict_donation_urgency(review_id)

    check(
        result["summary"]["eligibility_status"]
        == "REVIEW",
        "Insufficient delivery buffer requires review",
    )

    check(
        result["items"][0]["urgency_level"] is None,
        "Review item has no urgency classification",
    )

    check(
        result["items"][0]["confidence"] is None,
        "Review item has no confidence",
    )

    check(
        result["items"][0]["probabilities"] is None,
        "Review item has no probabilities",
    )

    check(
        prediction_count(review_id) == 1,
        "Review result persisted",
    )

    expired_id = create_test_donation(
        donor,
        expired_item=True,
    )

    result = predict_donation_urgency(expired_id)

    check(
        result["summary"]["eligibility_status"]
        == "REJECTED",
        "Expired food rejected",
    )

    check(
        result["items"][0]["urgency_level"] is None,
        "Expired food has no urgency classification",
    )

    check(
        prediction_count(expired_id) == 1,
        "Expired food result persisted",
    )

    deadline_id = create_test_donation(
        donor,
        pickup_hours=-1,
    )

    result = predict_donation_urgency(deadline_id)

    check(
        result["summary"]["eligibility_status"]
        == "REJECTED",
        "Expired pickup window rejected",
    )

    check(
        result["items"][0]["reason"]
        == "Pickup deadline has passed.",
        "Correct pickup expiry reason",
    )

    mixed_id = create_test_donation(
        donor,
        item_count=2,
        expired_item=True,
    )

    result = predict_donation_urgency(mixed_id)

    check(
        result["summary"]["eligible_items"] == 1,
        "Mixed donation eligible item counted",
    )

    check(
        result["summary"]["rejected_items"] == 1,
        "Mixed donation rejected item counted",
    )

    check(
        result["summary"]["eligibility_status"]
        == "REJECTED",
        "Rejected item blocks overall eligibility",
    )

    check(
        result["summary"]["urgency_level"] is None,
        "Ineligible donation has no aggregate urgency",
    )


def verify_aggregation():
    print("\nAGGREGATION RULES")
    print("=" * 50)

    eligible_low = {
        "eligibility_status": "ELIGIBLE",
        "urgency_level": "LOW",
    }

    eligible_medium = {
        "eligibility_status": "ELIGIBLE",
        "urgency_level": "MEDIUM",
    }

    eligible_high = {
        "eligibility_status": "ELIGIBLE",
        "urgency_level": "HIGH",
    }

    review = {
        "eligibility_status": "REVIEW",
        "urgency_level": None,
    }

    rejected = {
        "eligibility_status": "REJECTED",
        "urgency_level": None,
    }

    cases = [
        (
            [eligible_low],
            "ELIGIBLE",
            "LOW",
            "LOW aggregation",
        ),
        (
            [eligible_low, eligible_medium],
            "ELIGIBLE",
            "MEDIUM",
            "MEDIUM overrides LOW",
        ),
        (
            [eligible_medium, eligible_high],
            "ELIGIBLE",
            "HIGH",
            "HIGH overrides MEDIUM",
        ),
        (
            [eligible_high, review],
            "REVIEW",
            None,
            "REVIEW overrides eligible urgency",
        ),
        (
            [eligible_high, review, rejected],
            "REJECTED",
            None,
            "REJECTED overrides REVIEW",
        ),
    ]

    for inputs, status, urgency, label in cases:
        result = aggregate_urgency_results(inputs)

        check(
            result["eligibility_status"] == status
            and result["urgency_level"] == urgency,
            label,
        )

    expect_error(
        lambda: aggregate_urgency_results([]),
        ConflictError,
        "Empty aggregation rejected",
    )


def verify_lifecycle(donor):
    print("\nLIFECYCLE AND ERROR HANDLING")
    print("=" * 50)

    prioritized_id = create_test_donation(
        donor,
        status="PRIORITIZED",
    )

    result = predict_donation_urgency(
        prioritized_id
    )

    check(
        result["donation_status"] == "PRIORITIZED",
        "Prioritized donation supports prediction",
    )

    blocked_statuses = [
        "MATCHED",
        "ALLOCATED",
        "ACCEPTED",
        "VOLUNTEER_ASSIGNED",
        "PICKED_UP",
        "IN_TRANSIT",
        "DELIVERED",
        "COMPLETED",
        "CANCELLED",
        "EXPIRED",
        "REJECTED",
        "FAILED",
    ]

    for status in blocked_statuses:
        donation_id = create_test_donation(
            donor,
            status=status,
        )

        expect_error(
            lambda donation_id=donation_id: predict_donation_urgency(
                donation_id
            ),
            ConflictError,
            f"{status} prediction blocked",
        )

        check(
            prediction_count(donation_id) == 0,
            f"{status} creates no prediction records",
        )

    missing_id = uuid4()

    expect_error(
        lambda: predict_donation_urgency(missing_id),
        NotFoundError,
        "Nonexistent donation rejected",
    )

    expect_error(
        lambda: get_donation_urgency_history(
            missing_id
        ),
        NotFoundError,
        "Nonexistent donation history rejected",
    )

    empty_id = create_test_donation(
        donor,
        item_count=0,
    )

    expect_error(
        lambda: predict_donation_urgency(empty_id),
        ConflictError,
        "Empty donation rejected",
    )


def verify_atomicity(donor):
    print("\nTRANSACTION ATOMICITY")
    print("=" * 50)

    donation_id = create_test_donation(
        donor,
        item_count=2,
    )

    predictor = get_urgency_predictor()
    original_predict = predictor.predict

    calls = 0

    def failing_predict(features):
        nonlocal calls

        calls += 1

        if calls == 2:
            raise RuntimeError(
                "Simulated second item inference failure"
            )

        return original_predict(features)

    with patch.object(
        predictor,
        "predict",
        side_effect=failing_predict,
    ):
        expect_error(
            lambda donation_id=donation_id: predict_donation_urgency(
                donation_id
            ),
            ServiceUnavailableError,
            "Inference failure handled correctly",
        )

    check(
        calls == 2,
        "Failure simulated after first item inference",
    )

    check(
        prediction_count(donation_id) == 0,
        "No partial predictions persisted",
    )

    result = predict_donation_urgency(donation_id)

    check(
        result["summary"]["total_items"] == 2,
        "Prediction succeeds after failure removed",
    )

    check(
        prediction_count(donation_id) == 2,
        "Successful retry persists both predictions",
    )

    unavailable_id = create_test_donation(donor)

    with patch(
        "app.modules.predictions.urgency."
        "get_urgency_predictor",
        side_effect=RuntimeError(
            "Simulated model loading failure"
        ),
    ):
        expect_error(
            lambda: predict_donation_urgency(
                unavailable_id
            ),
            ServiceUnavailableError,
            "Unavailable model handled correctly",
        )

    check(
        prediction_count(unavailable_id) == 0,
        "Unavailable model creates no predictions",
    )


def cleanup():
    print("\nCLEANUP")
    print("=" * 50)

    db.session.rollback()

    for donation_id in temporary_ids:
        donation = db.session.get(
            Donation,
            donation_id,
        )

        if donation is not None:
            db.session.delete(donation)

    db.session.commit()

    remaining = db.session.scalar(
        select(func.count(Donation.id)).where(
            Donation.id.in_(temporary_ids)
        )
    )

    check(
        remaining == 0,
        "All temporary donations removed",
    )

    check(
        all(
            prediction_count(donation_id) == 0
            for donation_id in temporary_ids
        ),
        "Temporary prediction records removed",
    )

    print(
        f"Temporary donations cleaned: "
        f"{len(temporary_ids)}"
    )

    db.session.rollback()


def main():
    app = create_app()

    with app.app_context():
        donor = db.session.scalar(
            select(DonorProfile).where(
                DonorProfile.is_verified.is_(True),
                DonorProfile.address_id.is_not(None),
            )
        )

        if donor is None:
            raise RuntimeError(
                "Verified donor with address required."
            )

        try:
            verify_features()
            verify_single_item(donor)
            verify_multiple_items(donor)
            verify_eligibility(donor)
            verify_aggregation()
            verify_lifecycle(donor)
            verify_atomicity(donor)

        finally:
            cleanup()

    print("\n" + "=" * 50)
    print("URGENCY INTEGRATION VERIFICATION")
    print("=" * 50)

    print(f"Passed: {passed}")
    print(f"Failed: {failed}")
    print(f"Total: {passed + failed}")

    if failed:
        print("STATUS: URGENCY_INTEGRATION_FAILED")
        raise SystemExit(1)

    print("STATUS: URGENCY_INTEGRATION_VERIFIED")


if __name__ == "__main__":
    main()