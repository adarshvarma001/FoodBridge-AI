"""Functional verification of urgency prediction APIs."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

from flask_jwt_extended import create_access_token
from sqlalchemy import func, select

from app import create_app
from app.extensions import db
from app.models import (
    Donation,
    DonationItem,
    DonorProfile,
    UrgencyPrediction,
    User,
)

passed = 0
failed = 0

temporary_ids = []

BASE_URL = "/api/v1/predictions/urgency"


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
    print("=" * 50)


def auth_headers(user):
    token = create_access_token(
        identity=str(user.id)
    )

    return {
        "Authorization": f"Bearer {token}"
    }


def get_user(role):
    user = db.session.scalar(
        select(User).where(
            User.role == role,
            User.is_active.is_(True),
        )
    )

    if user is None:
        raise RuntimeError(
            f"Active {role} user required."
        )

    return user


def create_donation(
    donor,
    *,
    item_count=1,
    status="CREATED",
    remaining_hours=5,
    pickup_hours=2,
    expired_item=False,
    invalid_age=False,
):
    now = datetime.now(UTC)

    donation = Donation(
        id=uuid4(),
        donor_id=donor.id,
        pickup_address_id=donor.address_id,
        status=status,
        pickup_deadline=now + timedelta(
            hours=pickup_hours
        ),
        notes="Temporary urgency API verification",
    )

    for index in range(item_count):
        prepared_at = now - timedelta(hours=2)

        usable_until = now + timedelta(
            hours=remaining_hours
        )

        if expired_item and index == item_count - 1:
            usable_until = now - timedelta(minutes=15)

        if invalid_age:
            prepared_at = now + timedelta(minutes=15)

        donation.items.append(
            DonationItem(
                food_type="rice_based",
                food_category="vegetarian",
                quantity_kg=Decimal("15.00"),
                meal_count=50,
                prepared_at=prepared_at,
                usable_until=usable_until,
                storage_condition="insulated",
                packaging_type="covered_container",
            )
        )

    donation_id = donation.id

    temporary_ids.append(donation_id)

    db.session.add(donation)
    db.session.commit()

    return donation_id


def prediction_count(donation_id):
    return db.session.scalar(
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


def donation_status(donation_id):
    db.session.expire_all()

    return db.session.get(
        Donation,
        donation_id,
    ).status


def request_api(
    client,
    method,
    donation_id,
    headers=None,
    suffix="",
):
    response = client.open(
        f"{BASE_URL}/{donation_id}{suffix}",
        method=method,
        headers=headers or {},
    )

    # Release any read locks before direct DB checks.
    db.session.remove()

    return response


def verify_authentication(
    client,
    donor,
    headers,
):
    section("AUTHENTICATION AND RBAC")

    donation_id = create_donation(donor)

    endpoints = [
        ("POST", ""),
        ("GET", ""),
        ("GET", "/history"),
    ]

    for method, suffix in endpoints:
        response = request_api(
            client,
            method,
            donation_id,
            suffix=suffix,
        )

        check(
            response.status_code == 401,
            f"{method} {suffix or '/'} requires JWT",
        )

        response = request_api(
            client,
            method,
            donation_id,
            {
                "Authorization": "Bearer invalid-token"
            },
            suffix,
        )

        check(
            response.status_code in {401, 422},
            f"{method} {suffix or '/'} rejects invalid JWT",
        )

        for role in ("NGO", "VOLUNTEER"):
            response = request_api(
                client,
                method,
                donation_id,
                headers[role],
                suffix,
            )

            check(
                response.status_code == 403,
                f"{role} blocked from {method} "
                f"{suffix or '/'}",
            )

    check(
        prediction_count(donation_id) == 0,
        "Unauthorized requests create no predictions",
    )


def verify_ownership(
    client,
    donor,
    headers,
):
    section("OWNERSHIP AND ADMIN ACCESS")

    donation_id = create_donation(donor)

    for method, suffix in [
        ("POST", ""),
        ("GET", ""),
        ("GET", "/history"),
    ]:
        response = request_api(
            client,
            method,
            donation_id,
            headers["OTHER_DONOR"],
            suffix,
        )

        check(
            response.status_code == 404,
            f"Other donor denied: {method} "
            f"{suffix or '/'}",
        )

    check(
        prediction_count(donation_id) == 0,
        "Ownership violations create no predictions",
    )

    response = request_api(
        client,
        "POST",
        donation_id,
        headers["ADMIN"],
    )

    check(
        response.status_code == 201,
        "Administrator can generate prediction",
    )

    response = request_api(
        client,
        "GET",
        donation_id,
        headers["ADMIN"],
    )

    check(
        response.status_code == 200,
        "Administrator can retrieve prediction",
    )

    response = request_api(
        client,
        "GET",
        donation_id,
        headers["ADMIN"],
        "/history",
    )

    check(
        response.status_code == 200,
        "Administrator can retrieve history",
    )


def verify_generation(
    client,
    donor,
    headers,
):
    section("PREDICTION GENERATION")

    donation_id = create_donation(
        donor,
        item_count=3,
    )

    response = request_api(
        client,
        "GET",
        donation_id,
        headers,
    )

    check(
        response.status_code == 404,
        "Latest prediction unavailable before inference",
    )

    response = request_api(
        client,
        "GET",
        donation_id,
        headers,
        "/history",
    )

    check(
        response.status_code == 200,
        "Empty prediction history accessible",
    )

    check(
        response.get_json()["data"]["predictions"] == [],
        "Empty history returns empty list",
    )

    response = request_api(
        client,
        "POST",
        donation_id,
        headers,
    )

    check(
        response.status_code == 201,
        "Prediction generated successfully",
    )

    payload = response.get_json()
    result = payload["data"]

    check(
        payload["success"] is True,
        "Successful API response envelope",
    )

    check(
        result["donation_id"] == str(donation_id),
        "Correct donation identifier",
    )

    check(
        result["summary"]["eligibility_status"]
        == "ELIGIBLE",
        "Donation eligible",
    )

    check(
        result["summary"]["total_items"] == 3,
        "All three items processed",
    )

    check(
        len(result["items"]) == 3,
        "Three individual predictions returned",
    )

    check(
        result["donation_status"] == "PRIORITIZED",
        "API returns PRIORITIZED status",
    )

    check(
        donation_status(donation_id) == "PRIORITIZED",
        "Lifecycle transition persisted",
    )

    check(
        prediction_count(donation_id) == 3,
        "All predictions persisted",
    )

    response = request_api(
        client,
        "GET",
        donation_id,
        headers,
    )

    check(
        response.status_code == 200,
        "Latest prediction retrieved",
    )

    latest = response.get_json()["data"]

    check(
        latest["complete_batch"] is True,
        "Latest prediction batch complete",
    )

    check(
        latest["is_stale"] is False,
        "Fresh prediction not structurally stale",
    )

    check(
        latest["summary"] == result["summary"],
        "Latest prediction summary matches",
    )

    check(
        {
            item["id"]
            for item in latest["items"]
        }
        == {
            item["id"]
            for item in result["items"]
        },
        "Latest prediction identifiers match",
    )

    response = request_api(
        client,
        "POST",
        donation_id,
        headers,
    )

    check(
        response.status_code == 201,
        "Repeated prediction supported",
    )

    check(
        donation_status(donation_id) == "PRIORITIZED",
        "Repeated prediction preserves status",
    )

    check(
        prediction_count(donation_id) == 6,
        "Both prediction batches preserved",
    )

    return donation_id


def verify_history(
    client,
    donation_id,
    headers,
):
    section("PREDICTION HISTORY AND PAGINATION")

    response = request_api(
        client,
        "GET",
        donation_id,
        headers,
        "/history",
    )

    check(
        response.status_code == 200,
        "Prediction history retrieved",
    )

    data = response.get_json()["data"]

    check(
        len(data["predictions"]) == 6,
        "Six historical predictions returned",
    )

    check(
        data["pagination"]["total"] == 6,
        "Correct historical record count",
    )

    timestamps = [
        item["predicted_at"]
        for item in data["predictions"]
    ]

    check(
        timestamps == sorted(
            timestamps,
            reverse=True,
        ),
        "History sorted newest first",
    )

    page_one = request_api(
        client,
        "GET",
        donation_id,
        headers,
        "/history?page=1&per_page=2",
    ).get_json()["data"]

    page_two = request_api(
        client,
        "GET",
        donation_id,
        headers,
        "/history?page=2&per_page=2",
    ).get_json()["data"]

    check(
        len(page_one["predictions"]) == 2,
        "Page size respected",
    )

    check(
        page_one["pagination"]["total_pages"] == 3,
        "Correct total page count",
    )

    check(
        page_one["pagination"]["has_next"] is True,
        "Next page available",
    )

    check(
        page_two["pagination"]["has_previous"] is True,
        "Previous page available",
    )

    check(
        {
            item["id"]
            for item in page_one["predictions"]
        }.isdisjoint(
            {
                item["id"]
                for item in page_two["predictions"]
            }
        ),
        "Pagination does not duplicate records",
    )

    for query in [
        "page=0",
        "page=-1",
        "page=abc",
        "per_page=0",
        "per_page=101",
        "unknown=value",
    ]:
        response = request_api(
            client,
            "GET",
            donation_id,
            headers,
            f"/history?{query}",
        )

        check(
            response.status_code == 422,
            f"Invalid query rejected: {query}",
        )


def verify_lifecycle(
    client,
    donor,
    headers,
):
    section("ELIGIBILITY AND LIFECYCLE")

    cases = [
        (
            {"remaining_hours": 1, "pickup_hours": 0.8},
            "REVIEW",
            "CREATED",
            "Review donation",
        ),
        (
            {
                "status": "PRIORITIZED",
                "remaining_hours": 1,
                "pickup_hours": 0.8,
            },
            "REVIEW",
            "PRIORITIZED",
            "Previously prioritized review donation",
        ),
        (
            {"expired_item": True},
            "REJECTED",
            "EXPIRED",
            "Expired food",
        ),
        (
            {"pickup_hours": -1},
            "REJECTED",
            "EXPIRED",
            "Expired pickup",
        ),
        (
            {"invalid_age": True},
            "REJECTED",
            "REJECTED",
            "Invalid food age",
        ),
        (
            {
                "item_count": 2,
                "expired_item": True,
            },
            "REJECTED",
            "EXPIRED",
            "Mixed eligible and expired food",
        ),
    ]

    for options, eligibility, status, label in cases:
        donation_id = create_donation(
            donor,
            **options,
        )

        response = request_api(
            client,
            "POST",
            donation_id,
            headers,
        )

        check(
            response.status_code == 201,
            f"{label}: prediction recorded",
        )

        result = response.get_json()["data"]

        check(
            result["summary"]["eligibility_status"]
            == eligibility,
            f"{label}: correct eligibility",
        )

        check(
            result["donation_status"] == status,
            f"{label}: correct response status",
        )

        check(
            donation_status(donation_id) == status,
            f"{label}: status persisted",
        )

        check(
            result["summary"]["urgency_level"] is None,
            f"{label}: no aggregate urgency",
        )

    for status in [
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
    ]:
        donation_id = create_donation(
            donor,
            status=status,
        )

        response = request_api(
            client,
            "POST",
            donation_id,
            headers,
        )

        check(
            response.status_code == 409,
            f"{status} prediction blocked",
        )

        check(
            prediction_count(donation_id) == 0,
            f"{status} creates no predictions",
        )


def verify_profile(
    client,
    donor,
    headers,
):
    section("DONOR PROFILE VERIFICATION")

    donation_id = create_donation(donor)

    donor_id = donor.id

    profile = db.session.get(
        DonorProfile,
        donor_id,
    )

    original_verified = profile.is_verified

    try:
        profile.is_verified = False
        db.session.commit()

        response = request_api(
            client,
            "POST",
            donation_id,
            headers,
        )

        check(
            response.status_code == 403,
            "Unverified donor cannot generate prediction",
        )

        check(
            prediction_count(donation_id) == 0,
            "Unverified donor creates no predictions",
        )

        response = request_api(
            client,
            "GET",
            donation_id,
            headers,
            "/history",
        )

        check(
            response.status_code == 200,
            "Unverified donor can read own history",
        )

    finally:
        db.session.rollback()

        profile = db.session.get(
            DonorProfile,
            donor_id,
        )

        profile.is_verified = original_verified
        db.session.commit()

    check(
        db.session.get(
            DonorProfile,
            donor_id,
        ).is_verified == original_verified,
        "Original donor verification restored",
    )


def verify_staleness(
    client,
    donor,
    headers,
):
    section("STALE PREDICTIONS")

    donation_id = create_donation(
        donor,
        remaining_hours=1,
        pickup_hours=0.8,
    )

    response = request_api(
        client,
        "POST",
        donation_id,
        headers,
    )

    check(
        response.status_code == 201,
        "Initial review prediction generated",
    )

    donation = db.session.get(
        Donation,
        donation_id,
    )

    donation.pickup_deadline -= timedelta(minutes=10)
    db.session.commit()

    response = request_api(
        client,
        "GET",
        donation_id,
        headers,
    )

    check(
        response.get_json()["data"]["is_stale"] is True,
        "Changed pickup deadline detected",
    )

    donation = db.session.get(
        Donation,
        donation_id,
    )

    donation.pickup_deadline = (
        datetime.now(UTC) - timedelta(minutes=1)
    )

    db.session.commit()

    response = request_api(
        client,
        "GET",
        donation_id,
        headers,
    )

    check(
        response.get_json()["data"]["is_stale"] is True,
        "Expired donation marked stale",
    )


def verify_atomicity(
    client,
    donor,
    headers,
):
    section("ATOMICITY AND FAILURE HANDLING")

    donation_id = create_donation(
        donor,
        item_count=2,
    )

    with patch(
        "app.modules.predictions.urgency."
        "get_urgency_predictor",
        side_effect=RuntimeError(
            "Simulated unavailable model"
        ),
    ):
        response = request_api(
            client,
            "POST",
            donation_id,
            headers,
        )

    check(
        response.status_code == 503,
        "Unavailable model returns 503",
    )

    check(
        prediction_count(donation_id) == 0,
        "Model failure creates no predictions",
    )

    check(
        donation_status(donation_id) == "CREATED",
        "Model failure preserves donation status",
    )

    from app.modules.predictions import urgency

    original_transition = urgency.transition_donation

    def failing_transition(donation, target):
        original_transition(donation, target)

        raise RuntimeError(
            "Simulated failure after status change"
        )

    with patch(
        "app.modules.predictions.urgency."
        "transition_donation",
        side_effect=failing_transition,
    ):
        response = request_api(
            client,
            "POST",
            donation_id,
            headers,
        )

    check(
        response.status_code == 500,
        "Lifecycle failure returns server error",
    )

    check(
        prediction_count(donation_id) == 0,
        "Lifecycle failure rolls back predictions",
    )

    check(
        donation_status(donation_id) == "CREATED",
        "Lifecycle failure rolls back status",
    )

    response = request_api(
        client,
        "POST",
        donation_id,
        headers,
    )

    check(
        response.status_code == 201,
        "Successful retry after failure",
    )

    check(
        prediction_count(donation_id) == 2,
        "Retry persists both predictions",
    )

    check(
        donation_status(donation_id) == "PRIORITIZED",
        "Retry persists lifecycle transition",
    )


def verify_missing(
    client,
    headers,
):
    section("MISSING RESOURCES")

    missing_id = uuid4()

    for method, suffix in [
        ("POST", ""),
        ("GET", ""),
        ("GET", "/history"),
    ]:
        response = request_api(
            client,
            method,
            missing_id,
            headers,
            suffix,
        )

        check(
            response.status_code == 404,
            f"Missing donation: {method} "
            f"{suffix or '/'}",
        )


def cleanup():
    section("CLEANUP")

    db.session.rollback()

    for donation_id in temporary_ids:
        donation = db.session.get(
            Donation,
            donation_id,
        )

        if donation is not None:
            db.session.delete(donation)

    db.session.commit()

    check(
        db.session.scalar(
            select(func.count(Donation.id)).where(
                Donation.id.in_(temporary_ids)
            )
        ) == 0,
        "Temporary donations removed",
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

    db.session.remove()


def main():
    app = create_app(
        config_overrides={
            "PROPAGATE_EXCEPTIONS": False,
        }
    )

    client = app.test_client()

    with app.app_context():
        donor = db.session.scalar(
            select(DonorProfile)
            .join(
                User,
                DonorProfile.user_id == User.id,
            )
            .where(
                DonorProfile.is_verified.is_(True),
                DonorProfile.address_id.is_not(None),
                User.is_active.is_(True),
                User.role == "DONOR",
            )
        )

        if donor is None:
            raise RuntimeError(
                "Verified active donor required."
            )

        owner = db.session.get(
            User,
            donor.user_id,
        )

        other_donor = db.session.scalar(
            select(User)
            .join(
                DonorProfile,
                DonorProfile.user_id == User.id,
            )
            .where(
                User.role == "DONOR",
                User.is_active.is_(True),
                User.id != owner.id,
            )
        )

        if other_donor is None:
            raise RuntimeError(
                "Second active donor required "
                "for ownership verification."
            )

        headers = {
            "DONOR": auth_headers(owner),
            "OTHER_DONOR": auth_headers(other_donor),
            "ADMIN": auth_headers(get_user("ADMIN")),
            "NGO": auth_headers(get_user("NGO")),
            "VOLUNTEER": auth_headers(
                get_user("VOLUNTEER")
            ),
        }

        # Keep the donor attributes available when
        # request_api removes the scoped session.
        db.session.refresh(donor)
        db.session.expunge(donor)

        try:
            verify_authentication(
                client,
                donor,
                headers,
            )

            verify_ownership(
                client,
                donor,
                headers,
            )

            donation_id = verify_generation(
                client,
                donor,
                headers["DONOR"],
            )

            verify_history(
                client,
                donation_id,
                headers["DONOR"],
            )

            verify_lifecycle(
                client,
                donor,
                headers["DONOR"],
            )

            verify_profile(
                client,
                donor,
                headers["DONOR"],
            )

            verify_staleness(
                client,
                donor,
                headers["DONOR"],
            )

            verify_atomicity(
                client,
                donor,
                headers["DONOR"],
            )

            verify_missing(
                client,
                headers["DONOR"],
            )

        finally:
            cleanup()

    section("URGENCY API VERIFICATION")

    print(f"Passed: {passed}")
    print(f"Failed: {failed}")
    print(f"Total: {passed + failed}")

    if failed:
        print("STATUS: URGENCY_API_FAILED")
        raise SystemExit(1)

    print("STATUS: URGENCY_API_VERIFIED")


if __name__ == "__main__":
    main()