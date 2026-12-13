"""End-to-end verification of NGO inventory REST APIs."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

from flask_jwt_extended import create_access_token
from sqlalchemy import delete, select

from app import create_app
from app.extensions import db
from app.models import NGOInventory, NGOProfile, User

PASSED = 0
FAILED = 0

BASE = "/api/v1/inventory"


def section(title):
    print(f"\n{title}")
    print("=" * 65)


def check(condition, message):
    global PASSED, FAILED

    if condition:
        PASSED += 1
        print(f"[PASS] {message}")
    else:
        FAILED += 1
        print(f"[FAIL] {message}")


def expect(response, status, message):
    check(
        response.status_code == status,
        f"{message} (expected {status}, received {response.status_code})",
    )

    body = response.get_json()

    if response.status_code != status:
        print(f"Response: {body}")
        raise AssertionError(message)

    if status < 400:
        check(
            isinstance(body, dict) and body.get("success") is True,
            "Successful response envelope",
        )

        return body["data"]

    check(
        isinstance(body, dict) and body.get("success") is False,
        "Error response envelope",
    )

    return body


def snapshot():
    statement = select(
        NGOInventory.id,
        NGOInventory.ngo_id,
        NGOInventory.food_category,
        NGOInventory.available_meals,
        NGOInventory.quantity_kg,
        NGOInventory.expires_at,
        NGOInventory.created_at,
        NGOInventory.updated_at,
    ).order_by(NGOInventory.id)

    return [tuple(row) for row in db.session.execute(statement).all()]


def get_user(role):
    user = db.session.scalar(
        select(User)
        .where(
            User.role == role,
            User.is_active.is_(True),
        )
        .limit(1)
    )

    if user is None:
        raise RuntimeError(f"Active {role} account required.")

    return user


def auth_headers(user):
    token = create_access_token(identity=str(user.id))

    return {"Authorization": f"Bearer {token}"}


def run_verification(client):
    ngo = db.session.scalar(
        select(NGOProfile)
        .join(User, NGOProfile.user_id == User.id)
        .where(
            NGOProfile.is_verified.is_(True),
            NGOProfile.is_active.is_(True),
            User.is_active.is_(True),
        )
        .limit(1)
    )

    if ngo is None:
        raise RuntimeError("Active verified NGO required.")

    ngo_id = ngo.id
    user = db.session.get(User, ngo.user_id)

    admin = get_user("ADMIN")
    donor = get_user("DONOR")
    volunteer = get_user("VOLUNTEER")

    ngo_headers = auth_headers(user)
    admin_headers = auth_headers(admin)
    donor_headers = auth_headers(donor)
    volunteer_headers = auth_headers(volunteer)

    admin_query = f"?ngo_id={ngo_id}"

    # Isolate the selected NGO's stock for exact totals.
    db.session.execute(delete(NGOInventory).where(NGOInventory.ngo_id == ngo_id))

    db.session.commit()

    now = datetime.now(UTC)

    payload = {
        "food_category": "vegetarian",
        "available_meals": 100,
        "quantity_kg": "25.00",
        "expires_at": (now + timedelta(hours=5)).isoformat(),
    }

    section("1. AUTHENTICATION")

    expect(
        client.get(BASE),
        401,
        "Missing JWT rejected",
    )

    expect(
        client.get(
            BASE,
            headers={"Authorization": "Bearer invalid-token"},
        ),
        401,
        "Invalid JWT rejected",
    )

    expired_token = create_access_token(
        identity=str(user.id),
        expires_delta=timedelta(seconds=-60),
    )

    expect(
        client.get(
            BASE,
            headers={"Authorization": f"Bearer {expired_token}"},
        ),
        401,
        "Expired JWT rejected",
    )

    section("2. INVENTORY CREATION")

    created = expect(
        client.post(
            BASE,
            json=payload,
            headers=ngo_headers,
        ),
        201,
        "Inventory created",
    )

    inventory_id = created["id"]
    detail_url = f"{BASE}/{inventory_id}"
    consume_url = f"{detail_url}/consume"

    check(
        created["available_meals"] == 100,
        "Initial meal count correct",
    )

    check(
        created["quantity_kg"] == "25.00",
        "Initial weight correct",
    )

    check(
        created["status"] == "AVAILABLE",
        "Initial status available",
    )

    check(
        created["ngo_id"] == str(ngo_id),
        "Correct NGO ownership",
    )

    section("3. INVENTORY RETRIEVAL")

    detail = expect(
        client.get(
            detail_url,
            headers=ngo_headers,
        ),
        200,
        "Inventory detail retrieved",
    )

    check(
        detail["id"] == inventory_id,
        "Correct inventory identifier",
    )

    expect(
        client.get(
            BASE,
            headers=ngo_headers,
        ),
        200,
        "Inventory list retrieved",
    )

    expect(
        client.get(
            f"{BASE}?status=AVAILABLE",
            headers=ngo_headers,
        ),
        200,
        "Available inventory filter accepted",
    )

    expect(
        client.get(
            f"{BASE}?food_category=vegetarian",
            headers=ngo_headers,
        ),
        200,
        "Category filter accepted",
    )

    listing = expect(
        client.get(
            f"{BASE}?page=1&per_page=1",
            headers=ngo_headers,
        ),
        200,
        "Pagination accepted",
    )

    check(
        listing["pagination"]["page"] == 1,
        "Pagination page correct",
    )

    check(
        listing["pagination"]["per_page"] == 1,
        "Pagination size correct",
    )

    expect(
        client.get(
            f"{BASE}/{uuid4()}",
            headers=ngo_headers,
        ),
        404,
        "Unknown inventory rejected",
    )

    section("4. INVENTORY CORRECTION")

    updated = expect(
        client.patch(
            detail_url,
            json={
                "available_meals": 120,
                "quantity_kg": "30.00",
            },
            headers=ngo_headers,
        ),
        200,
        "Inventory correction successful",
    )

    check(
        updated["available_meals"] == 120,
        "Corrected meal count",
    )

    check(
        updated["quantity_kg"] == "30.00",
        "Corrected weight",
    )

    check(
        updated["food_category"] == "vegetarian",
        "Unmodified category preserved",
    )

    section("5. PARTIAL CONSUMPTION")

    consumed = expect(
        client.post(
            consume_url,
            json={
                "consumed_meals": 40,
                "consumed_quantity_kg": "10.00",
            },
            headers=ngo_headers,
        ),
        200,
        "Partial consumption successful",
    )

    check(
        consumed["available_meals"] == 80,
        "Remaining meals equal 80",
    )

    check(
        consumed["quantity_kg"] == "20.00",
        "Remaining weight equals 20 kg",
    )

    check(
        consumed["status"] == "AVAILABLE",
        "Partial batch remains available",
    )

    section("6. INVENTORY SUMMARY")

    summary = expect(
        client.get(
            f"{BASE}/summary",
            headers=ngo_headers,
        ),
        200,
        "Inventory summary retrieved",
    )

    check(
        summary["available_meals"] == 80,
        "Aggregated meal count correct",
    )

    check(
        summary["quantity_kg"] == "20.00",
        "Aggregated weight correct",
    )

    check(
        summary["available_batches"] == 1,
        "Available batch count correct",
    )

    check(
        len(summary["categories"]) == 6,
        "All six categories returned",
    )

    section("7. INVALID REQUESTS")

    invalid_payloads = [
        (
            {"available_meals": -1},
            "Negative meals rejected",
        ),
        (
            {"available_meals": True},
            "Boolean meal count rejected",
        ),
        (
            {"quantity_kg": "1.234"},
            "Excess weight precision rejected",
        ),
        (
            {"food_category": "invalid"},
            "Unknown category rejected",
        ),
        (
            {"expires_at": (now - timedelta(hours=1)).isoformat()},
            "Past expiry rejected",
        ),
        (
            {"ngo_id": str(uuid4())},
            "Ownership injection rejected",
        ),
    ]

    for changes, message in invalid_payloads:
        expect(
            client.post(
                BASE,
                json={**payload, **changes},
                headers=ngo_headers,
            ),
            422,
            message,
        )

    expect(
        client.patch(
            detail_url,
            json={},
            headers=ngo_headers,
        ),
        422,
        "Empty correction rejected",
    )

    expect(
        client.post(
            BASE,
            json=[],
            headers=ngo_headers,
        ),
        422,
        "Non-object JSON rejected",
    )

    expect(
        client.post(
            BASE,
            data="{invalid",
            content_type="application/json",
            headers=ngo_headers,
        ),
        400,
        "Malformed JSON rejected",
    )

    expect(
        client.post(
            BASE,
            data="invalid",
            content_type="text/plain",
            headers=ngo_headers,
        ),
        415,
        "Unsupported content type rejected",
    )

    invalid_queries = [
        "page=0",
        "per_page=101",
        "status=UNKNOWN",
        "ngo_id=invalid",
        "page=1&page=2",
        "unknown_field=value",
    ]

    for query in invalid_queries:
        expect(
            client.get(
                f"{BASE}?{query}",
                headers=ngo_headers,
            ),
            422,
            f"Invalid query rejected: {query}",
        )

    section("8. OVERCONSUMPTION AND ROLLBACK")

    expect(
        client.post(
            consume_url,
            json={
                "consumed_meals": 81,
                "consumed_quantity_kg": "10.00",
            },
            headers=ngo_headers,
        ),
        409,
        "Meal overconsumption rejected",
    )

    expect(
        client.post(
            consume_url,
            json={
                "consumed_meals": 10,
                "consumed_quantity_kg": "21.00",
            },
            headers=ngo_headers,
        ),
        409,
        "Weight overconsumption rejected",
    )

    expect(
        client.post(
            consume_url,
            json={
                "consumed_meals": 80,
                "consumed_quantity_kg": "10.00",
            },
            headers=ngo_headers,
        ),
        422,
        "Inconsistent remaining stock rejected",
    )

    unchanged = expect(
        client.get(
            detail_url,
            headers=ngo_headers,
        ),
        200,
        "Stock retrieved after rejected operations",
    )

    check(
        unchanged["available_meals"] == 80 and unchanged["quantity_kg"] == "20.00",
        "Rejected operations preserve stock",
    )

    section("9. ROLE-BASED ACCESS CONTROL")

    operations = [
        ("POST", BASE, payload),
        ("GET", BASE, None),
        ("GET", f"{BASE}/summary", None),
        ("GET", detail_url, None),
        ("PATCH", detail_url, {"available_meals": 50}),
        (
            "POST",
            consume_url,
            {
                "consumed_meals": 10,
                "consumed_quantity_kg": "2.50",
            },
        ),
    ]

    for role, headers in [
        ("DONOR", donor_headers),
        ("VOLUNTEER", volunteer_headers),
    ]:
        for method, url, data in operations:
            expect(
                client.open(
                    url,
                    method=method,
                    json=data,
                    headers=headers,
                ),
                403,
                f"{role} cannot access {method} {url}",
            )

    for url in [
        BASE,
        f"{BASE}/summary",
        detail_url,
    ]:
        expect(
            client.get(
                url + admin_query,
                headers=admin_headers,
            ),
            200,
            f"Admin can read {url}",
        )

        expect(
            client.get(
                url,
                headers=admin_headers,
            ),
            422,
            "Admin requires explicit NGO identifier",
        )

    for method, url, data in operations:
        if method == "GET":
            continue

        expect(
            client.open(
                url + admin_query,
                method=method,
                json=data,
                headers=admin_headers,
            ),
            403,
            f"Admin cannot modify inventory: {method}",
        )

    section("10. NGO OWNERSHIP")

    expect(
        client.get(
            f"{BASE}?ngo_id={uuid4()}",
            headers=ngo_headers,
        ),
        404,
        "Unauthorized NGO identifier rejected",
    )

    other_ngo = db.session.scalar(
        select(NGOProfile).where(NGOProfile.id != ngo_id).limit(1)
    )

    if other_ngo is None:
        raise RuntimeError("A second NGO profile is required.")

    foreign_batch = NGOInventory(
        ngo_id=other_ngo.id,
        food_category="fruit",
        available_meals=40,
        quantity_kg=Decimal("10.00"),
        expires_at=now + timedelta(hours=5),
    )

    db.session.add(foreign_batch)
    db.session.flush()

    foreign_id = foreign_batch.id

    db.session.commit()

    foreign_url = f"{BASE}/{foreign_id}"

    expect(
        client.get(
            foreign_url,
            headers=ngo_headers,
        ),
        404,
        "Cross-NGO inventory retrieval rejected",
    )

    expect(
        client.patch(
            foreign_url,
            json={"available_meals": 20},
            headers=ngo_headers,
        ),
        404,
        "Cross-NGO modification rejected",
    )

    expect(
        client.post(
            f"{foreign_url}/consume",
            json={
                "consumed_meals": 10,
                "consumed_quantity_kg": "2.50",
            },
            headers=ngo_headers,
        ),
        404,
        "Cross-NGO consumption rejected",
    )

    section("11. EXPIRY-AWARE AGGREGATION")

    expired = NGOInventory(
        ngo_id=ngo_id,
        food_category="bakery",
        available_meals=50,
        quantity_kg=Decimal("12.50"),
        expires_at=now - timedelta(hours=1),
    )

    db.session.add(expired)
    db.session.flush()

    expired_id = expired.id

    db.session.commit()

    expired_url = f"{BASE}/{expired_id}"

    expired_detail = expect(
        client.get(
            expired_url,
            headers=ngo_headers,
        ),
        200,
        "Expired batch remains retrievable",
    )

    check(
        expired_detail["status"] == "EXPIRED",
        "Expired batch classified correctly",
    )

    summary = expect(
        client.get(
            f"{BASE}/summary",
            headers=ngo_headers,
        ),
        200,
        "Summary excludes expired inventory",
    )

    check(
        summary["available_meals"] == 80,
        "Expired meals excluded from stock",
    )

    check(
        summary["quantity_kg"] == "20.00",
        "Expired weight excluded from stock",
    )

    expect(
        client.patch(
            expired_url,
            json={"expires_at": (now + timedelta(hours=10)).isoformat()},
            headers=ngo_headers,
        ),
        409,
        "Expired batch cannot be reopened",
    )

    expect(
        client.post(
            f"{expired_url}/consume",
            json={
                "consumed_meals": 10,
                "consumed_quantity_kg": "2.50",
            },
            headers=ngo_headers,
        ),
        409,
        "Expired batch cannot be consumed",
    )

    section("12. FULL CONSUMPTION")

    completed = expect(
        client.post(
            consume_url,
            json={
                "consumed_meals": 80,
                "consumed_quantity_kg": "20.00",
            },
            headers=ngo_headers,
        ),
        200,
        "Full consumption successful",
    )

    check(
        completed["status"] == "CONSUMED",
        "Batch classified as consumed",
    )

    check(
        completed["available_meals"] == 0,
        "Remaining meals equal zero",
    )

    check(
        completed["quantity_kg"] == "0.00",
        "Remaining weight equals zero",
    )

    summary = expect(
        client.get(
            f"{BASE}/summary",
            headers=ngo_headers,
        ),
        200,
        "Final inventory summary retrieved",
    )

    check(
        summary["available_meals"] == 0,
        "Final available meals equal zero",
    )

    check(
        summary["quantity_kg"] == "0.00",
        "Final available weight equals zero",
    )

    check(
        summary["available_batches"] == 0,
        "No available batches remain",
    )

    expect(
        client.post(
            consume_url,
            json={
                "consumed_meals": 1,
                "consumed_quantity_kg": "0.25",
            },
            headers=ngo_headers,
        ),
        409,
        "Repeated consumption rejected",
    )

    expect(
        client.patch(
            detail_url,
            json={
                "available_meals": 100,
                "quantity_kg": "25.00",
            },
            headers=ngo_headers,
        ),
        409,
        "Consumed inventory cannot be reopened",
    )

    section("13. NGO VERIFICATION STATUS")

    ngo = db.session.get(NGOProfile, ngo_id)
    ngo.is_verified = False
    db.session.commit()

    expect(
        client.get(
            BASE,
            headers=ngo_headers,
        ),
        403,
        "Unverified NGO access rejected",
    )

    expect(
        client.get(
            f"{BASE}/summary",
            headers=ngo_headers,
        ),
        403,
        "Unverified NGO summary rejected",
    )

    ngo = db.session.get(NGOProfile, ngo_id)
    ngo.is_verified = True
    ngo.is_active = False
    db.session.commit()

    expect(
        client.get(
            BASE,
            headers=ngo_headers,
        ),
        403,
        "Inactive NGO access rejected",
    )


def main():
    app = create_app(
        config_overrides={
            "RATELIMIT_ENABLED": False,
        }
    )

    with app.app_context():
        original_snapshot = snapshot()

        original_profiles = db.session.execute(
            select(
                NGOProfile.id,
                NGOProfile.is_verified,
                NGOProfile.is_active,
            ).order_by(NGOProfile.id)
        ).all()

        db.session.remove()

        connection = db.engine.connect()
        transaction = connection.begin()

        db.session.configure(
            bind=connection,
            join_transaction_mode="create_savepoint",
        )

        session = db.session()

        # Force Flask-SQLAlchemy to use the isolated
        # connection rather than its default engine.
        session.get_bind = lambda *args, **kwargs: connection

        try:
            client = app.test_client()

            run_verification(client)

        finally:
            db.session.remove()

            if transaction.is_active:
                transaction.rollback()

            connection.close()

            db.session.configure(
                bind=None,
                join_transaction_mode="conditional_savepoint",
            )

            section("14. DATABASE PRESERVATION")

            check(
                snapshot() == original_snapshot,
                "Original inventory records preserved",
            )

            final_profiles = db.session.execute(
                select(
                    NGOProfile.id,
                    NGOProfile.is_verified,
                    NGOProfile.is_active,
                ).order_by(NGOProfile.id)
            ).all()

            check(
                final_profiles == original_profiles,
                "Original NGO verification states preserved",
            )

            db.session.remove()

    section("INVENTORY API INTEGRATION VERIFICATION")

    print(f"Passed: {PASSED}")
    print(f"Failed: {FAILED}")
    print(f"Total:  {PASSED + FAILED}")

    if FAILED == 0:
        print("STATUS: INVENTORY_API_VERIFIED")

    return 1 if FAILED else 0


if __name__ == "__main__":
    raise SystemExit(main())
