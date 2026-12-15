"""Permanent Stage 7 allocation verification.

Default mode uses savepoints and rolls back every fixture, including service
commits. --concurrency additionally requires FOODBRIDGE_DISPOSABLE_DB=1 and a
foodbridge_ci or foodbridge_allocation_test database. It uses real independent
PostgreSQL connections and cleans only rows created in that disposable database.
Demand forecast rows from matching fixtures are stored test forecasts, not new
inference. Urgency prediction uses the actual trained artifact.
"""

import argparse
import json
import os
import secrets
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from threading import Barrier
from uuid import UUID, uuid4

from flask_jwt_extended import create_access_token
from sqlalchemy import delete, event, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import scoped_session, sessionmaker

from app import create_app
from app.core.exceptions import ConflictError
from app.extensions import db
from app.models import (
    Allocation,
    AllocationItem,
    Donation,
    DonorProfile,
    NGOProfile,
    User,
)
from app.modules.allocation.demand import (
    resolve_effective_demand,
    resolve_incoming_reservations,
)
from app.modules.allocation.services import (
    allocate_donation,
    resolve_remaining_donation_supply,
)
from app.modules.inventory.services import create_inventory
from app.modules.predictions.urgency import predict_donation_urgency
from scripts.verify_matching import create_fixtures, database_snapshot, food_item

passed = 0
failed = 0
PREFIX = "/api/v1/allocations"


def check(condition, message):
    global passed, failed
    if condition:
        passed += 1
        print(f"[PASS] {message}")
    else:
        failed += 1
        print(f"[FAIL] {message}")


def expect_error(operation, error_type, message):
    try:
        operation()
    except error_type:
        check(True, message)
    else:
        check(False, message)


@contextmanager
def rollback_database():
    original = db.session
    with db.engine.connect() as connection:
        outer = connection.begin()
        before = database_snapshot(connection)
        session = scoped_session(
            sessionmaker(bind=connection, join_transaction_mode="create_savepoint")
        )
        db.session = session
        try:
            yield connection
        finally:
            try:
                session.remove()
            finally:
                db.session = original
                check(
                    outer.is_active,
                    "Service commits remain inside rollback-protected outer transaction",
                )
                outer.rollback()
                check(
                    database_snapshot(connection) == before,
                    "Original table counts and complete row fingerprints preserved",
                )
                check(db.session is original, "Original session configuration restored")


@contextmanager
def scenario(connection):
    # An external savepoint survives a service-level session.rollback().
    db.session.remove()
    savepoint = connection.begin_nested()
    before = database_snapshot(connection)
    try:
        yield
    finally:
        db.session.remove()
        check(savepoint.is_active, "Scenario rollback boundary preserved")
        savepoint.rollback()
        check(
            database_snapshot(connection) == before,
            "Scenario changes fully rolled back",
        )


def setup_fixtures():
    donation_id, donor_id, ngos = create_fixtures()
    for name, identity in ngos.items():
        ngo = db.session.get(NGOProfile, identity)
        ngo.is_active = name in ("full", "tie", "capacity-limited", "incompatible")
        if name == "full":
            ngo.current_beneficiaries = 80  # 20 stock + 30 incoming -> 30 unmet.
        elif name == "tie":
            ngo.current_beneficiaries = 40
    donor_user = db.session.get(DonorProfile, donor_id).user_id
    admin = User(
        full_name="Allocation verification admin",
        email=f"allocation-admin-{uuid4().hex}@foodbridge.example",
        role="ADMIN",
        password_hash="unused-fixture",
        is_active=True,
    )
    outsider = User(
        full_name="Other allocation donor",
        email=f"allocation-other-{uuid4().hex}@foodbridge.example",
        role="DONOR",
        password_hash="unused-fixture",
        is_active=True,
    )
    db.session.add_all([admin, outsider])
    db.session.flush()
    source = db.session.get(DonorProfile, donor_id)
    profile = DonorProfile(
        user_id=outsider.id,
        donor_type="restaurant",
        organization_name="Other allocation donor",
        address_id=source.address_id,
        is_verified=True,
    )
    db.session.add(profile)
    db.session.flush()
    values = {
        "donation_id": donation_id,
        "donor_id": donor_id,
        "donor_user": donor_user,
        "admin_user": admin.id,
        "other_donor_user": outsider.id,
        "other_donor_id": profile.id,
        "ngos": ngos,
        "ngo_users": {
            name: db.session.get(NGOProfile, pk).user_id for name, pk in ngos.items()
        },
    }
    db.session.commit()
    return values


def actor(identity):
    return db.session.get(User, identity, populate_existing=True)


def api(client, method, path, user_id=None, expected=200, body=None):
    headers = (
        {"Authorization": f"Bearer {create_access_token(identity=str(user_id))}"}
        if user_id
        else {}
    )
    response = client.open(path, method=method, headers=headers, json=body)
    check(
        response.status_code == expected,
        f"API {method} {path.rsplit('/', 1)[-1]} -> {expected}",
    )
    if response.status_code != expected:
        raise AssertionError("Unexpected allocation API response")
    return response.get_json().get("data")


def verify_reservations_and_api(app, connection, fixture):
    d = fixture["donation_id"]
    owner = fixture["donor_user"]
    client = app.test_client()
    with scenario(connection):
        before = database_snapshot(connection)
        result = api(
            client,
            "POST",
            f"{PREFIX}/donations/{d}",
            owner,
            201,
            {"candidate_limit": 100},
        )
        check(
            result["outcome"] == "PARTIAL"
            and result["newly_allocated_meals"] == 95
            and result["remaining_meals"] == 5,
            "Real multi-NGO allocation supports explicit residual supply",
        )
        check(
            result["newly_allocated_quantity_kg"] == "23.75"
            and result["remaining_quantity_kg"] == "1.25"
            and result["allocation_coverage_percent"] == 95.0,
            "Batch meal/kg conservation and coverage",
        )
        check(
            [a["allocated_meals"] for a in result["allocations"]] == [40, 30, 25],
            "Ranked NGOs receive deterministic separate portions",
        )
        check(
            all(
                a["status"] == "PENDING" and a["accepted_at"] is None and a["items"]
                for a in result["allocations"]
            ),
            "One nonempty PENDING header per selected NGO",
        )
        check(
            len({a["ngo_id"] for a in result["allocations"]}) == 3
            and result["donation_status"] == "ALLOCATED",
            "Initial batch and parent lifecycle committed atomically",
        )
        check(
            result["matching"]["matching_algorithm"] == "weighted_matching_v1",
            "Weighted matching metadata preserved",
        )
        after = database_snapshot(connection)
        check(
            after["ngo_inventory"] == before["ngo_inventory"]
            and after["urgency_predictions"] == before["urgency_predictions"]
            and after["demand_predictions"] == before["demand_predictions"],
            "Reservation creates no inventory or additional predictions",
        )
        check(
            json.loads(json.dumps(result)) == result
            and "password_hash" not in str(result),
            "Structured response is JSON-safe without account payloads",
        )
        print(
            "ALLOCATION EXAMPLE:",
            json.dumps(
                {
                    "outcome": result["outcome"],
                    "new_meals": result["newly_allocated_meals"],
                    "remaining_meals": result["remaining_meals"],
                    "ngos": [
                        {
                            "name": a["organization_name"],
                            "meals": a["allocated_meals"],
                            "kg": a["allocated_quantity_kg"],
                        }
                        for a in result["allocations"]
                    ],
                }
            ),
        )
        api(client, "POST", f"{PREFIX}/donations/{d}", owner, 409, {})
        check(
            database_snapshot(connection) == after,
            "Duplicate initial request creates no reservations",
        )
        api(client, "GET", f"{PREFIX}/donations/{d}", fixture["other_donor_user"], 404)
        api(client, "GET", f"{PREFIX}/donations/{d}", fixture["admin_user"])
        for index, allocation in enumerate(result["allocations"]):
            ngo_user = db.session.get(NGOProfile, UUID(allocation["ngo_id"])).user_id
            api(client, "GET", f"{PREFIX}/{allocation['id']}", ngo_user)
            visible = api(client, "GET", f"{PREFIX}/donations/{d}", ngo_user)
            check(
                len(visible["allocations"]) == 1,
                "NGO donation retrieval excludes other NGO allocations",
            )
            api(
                client,
                "GET",
                f"{PREFIX}/{allocation['id']}",
                fixture["ngo_users"]["incompatible"],
                404,
            )
            api(
                client,
                "POST",
                f"{PREFIX}/{allocation['id']}/accept",
                fixture["ngo_users"]["incompatible"],
                404,
                {},
            )
            incoming = resolve_incoming_reservations(UUID(allocation["ngo_id"]))[
                "incoming_reserved_meals"
            ]
            decision = "accept" if index == 0 else "reject"
            response = api(
                client,
                "POST",
                f"{PREFIX}/{allocation['id']}/{decision}",
                ngo_user,
                body={},
            )
            check(
                (response["allocation"]["accepted_at"] is not None) == (index == 0),
                "accepted_at only accompanies acceptance",
            )
            expected = "ALLOCATED" if index < 2 else "ACCEPTED"
            check(
                response["donation_status"] == expected,
                "Donation waits for pending responses before ACCEPTED aggregation",
            )
            updated_incoming = resolve_incoming_reservations(
                UUID(allocation["ngo_id"])
            )["incoming_reserved_meals"]
            check(
                updated_incoming
                == incoming
                - (allocation["allocated_meals"] if decision == "reject" else 0),
                "Rejection releases incoming demand but acceptance preserves reservation",
            )
            api(
                client,
                "POST",
                f"{PREFIX}/{allocation['id']}/{decision}",
                ngo_user,
                409,
                {},
            )
        check(
            resolve_remaining_donation_supply(d)["remaining_meals"] == 5,
            "Rejected source food is not automatically redistributed",
        )
        check(
            database_snapshot(connection)["ngo_inventory"] == before["ngo_inventory"],
            "NGO responses do not prematurely increase inventory",
        )
        api(client, "POST", f"{PREFIX}/donations/{d}", owner, 409, {})


def verify_engine_cases(app, connection, fixture):
    d = fixture["donation_id"]
    owner = fixture["donor_user"]
    client = app.test_client()
    with scenario(connection):
        db.session.get(NGOProfile, fixture["ngos"]["tie"]).current_beneficiaries = 70
        db.session.flush()
        result = allocate_donation(actor(owner), d, candidate_limit=100)
        check(
            result["outcome"] == "FULL"
            and result["newly_allocated_meals"] == 100
            and result["remaining_quantity_kg"] == "0.00",
            "Full allocation exhausts both meals and kilograms",
        )
        check(
            len(result["allocations"]) == 2,
            "Full donation can be distributed across multiple NGOs",
        )
    with scenario(connection):
        for pk in fixture["ngos"].values():
            db.session.get(NGOProfile, pk).is_active = False
        db.session.flush()
        result = allocate_donation(actor(owner), d, candidate_limit=100)
        check(
            result["outcome"] == "NO_ALLOCATION"
            and not result["allocations"]
            and result["donation_status"] == "PRIORITIZED",
            "No eligible NGO leaves donation PRIORITIZED without headers",
        )
    with scenario(connection):
        for name, pk in fixture["ngos"].items():
            db.session.get(NGOProfile, pk).is_active = name == "forecast-partial"
        db.session.flush()
        result = allocate_donation(actor(owner), d, candidate_limit=100)
        check(
            result["newly_allocated_meals"] == 51 and result["remaining_meals"] == 49,
            "Stored forecast fixture (not inference), stock and reservations constrain partial compatibility",
        )
        check(
            all(
                item["food_category"] == "vegetarian"
                for a in result["allocations"]
                for item in a["items"]
            ),
            "Only compatible remaining food items persisted",
        )
    with scenario(connection):
        result = allocate_donation(actor(owner), d, candidate_limit=100)
        for a in result["allocations"]:
            user = db.session.get(NGOProfile, UUID(a["ngo_id"])).user_id
            response = api(client, "POST", f"{PREFIX}/{a['id']}/reject", user, body={})
        check(
            response["donation_status"] == "FAILED",
            "All rejected allocations aggregate to FAILED",
        )
        expect_error(
            lambda: allocate_donation(actor(owner), d),
            ConflictError,
            "All-rejected batch cannot be automatically reallocated",
        )
    with scenario(connection):
        before = database_snapshot(connection)

        def fail_items(conn, cursor, statement, parameters, context, executemany):
            if statement.startswith("INSERT INTO allocation_items"):
                raise RuntimeError("Intentional batch persistence failure")

        event.listen(connection, "before_cursor_execute", fail_items)
        try:
            expect_error(
                lambda: allocate_donation(actor(owner), d, candidate_limit=100),
                RuntimeError,
                "Failure during item persistence is surfaced",
            )
        finally:
            event.remove(connection, "before_cursor_execute", fail_items)
        check(
            database_snapshot(connection) == before,
            "Failure rolls back headers, items and donation lifecycle together",
        )
    with scenario(connection):
        result = allocate_donation(actor(owner), d, candidate_limit=100)
        first = result["allocations"][0]
        ngo = db.session.get(NGOProfile, UUID(first["ngo_id"]))
        ngo_user = ngo.user_id
        donation = db.session.get(Donation, d)
        donation.pickup_deadline = datetime.now(UTC) - timedelta(minutes=1)
        db.session.commit()
        api(client, "POST", f"{PREFIX}/{first['id']}/accept", ngo_user, 409, {})
        row = db.session.get(Allocation, UUID(first["id"]))
        check(
            row.status == "PENDING" and row.accepted_at is None,
            "Expired food acceptance is rejected without state changes",
        )
    with scenario(connection):
        result = allocate_donation(actor(owner), d, candidate_limit=100)
        first = result["allocations"][0]
        ngo = db.session.get(NGOProfile, UUID(first["ngo_id"]))
        user_id = ngo.user_id
        source = db.session.get(Donation, d)
        source.items[0].usable_until = datetime.now(UTC) + timedelta(minutes=1)
        db.session.commit()
        api(client, "POST", f"{PREFIX}/{first['id']}/accept", user_id, 409, {})
        check(
            db.session.get(Allocation, UUID(first["id"])).status == "PENDING",
            "Actual urgency eligibility is rechecked before NGO acceptance",
        )
    with scenario(connection):
        result = allocate_donation(actor(owner), d, candidate_limit=100)
        first = result["allocations"][0]
        ngo = db.session.get(NGOProfile, UUID(first["ngo_id"]))
        user_id = ngo.user_id
        old_capacity = ngo.daily_capacity_meals
        api(
            client,
            "PATCH",
            "/api/v1/ngos/me",
            user_id,
            409,
            {"daily_capacity_meals": 1},
        )
        check(
            db.session.get(NGOProfile, UUID(first["ngo_id"])).daily_capacity_meals
            == old_capacity,
            "Capacity edit cannot invalidate existing reservations",
        )
    with scenario(connection):
        source = db.session.get(Donation, d)
        tiny = Donation(
            donor_id=source.donor_id,
            pickup_address_id=source.pickup_address_id,
            status="CREATED",
            pickup_deadline=datetime.now(UTC) + timedelta(hours=2),
            items=[food_item("vegetarian", 3)],
        )
        tiny.items[0].quantity_kg = Decimal("1.00")
        db.session.add(tiny)
        for name, beneficiaries in (("full", 51), ("tie", 1), ("capacity-limited", 16)):
            db.session.get(
                NGOProfile, fixture["ngos"][name]
            ).current_beneficiaries = beneficiaries
        db.session.flush()
        tiny_id = tiny.id
        predict_donation_urgency(tiny_id, apply_lifecycle=True)
        result = allocate_donation(actor(owner), tiny_id, candidate_limit=100)
        check(
            [a["allocated_quantity_kg"] for a in result["allocations"]]
            == ["0.33", "0.33", "0.34"],
            "Persisted proportional slices round down and final slice receives residual",
        )
        check(
            result["outcome"] == "FULL"
            and result["newly_allocated_quantity_kg"] == "1.00",
            "Fractional persisted batch conserves exact kilograms",
        )
    with scenario(connection):
        result = allocate_donation(actor(owner), d, candidate_limit=100)
        first = result["allocations"][0]
        ngo = db.session.get(NGOProfile, UUID(first["ngo_id"]))
        user_id = ngo.user_id
        ngo.accepted_food_categories = ["non_vegetarian"]
        db.session.commit()
        api(client, "POST", f"{PREFIX}/{first['id']}/accept", user_id, 409, {})
    with scenario(connection):
        result = allocate_donation(actor(owner), d, candidate_limit=100)
        first = result["allocations"][0]
        user = actor(db.session.get(NGOProfile, UUID(first["ngo_id"])).user_id)
        expect_error(
            lambda: create_inventory(
                user,
                {
                    "food_category": "vegetarian",
                    "available_meals": 1000,
                    "quantity_kg": "250.00",
                    "expires_at": (datetime.now(UTC) + timedelta(hours=4)).isoformat(),
                },
            ),
            ConflictError,
            "Inventory writer cannot invalidate promised incoming capacity",
        )
    with scenario(connection):
        source = db.session.get(Donation, d)
        other = Donation(
            donor_id=source.donor_id,
            pickup_address_id=source.pickup_address_id,
            status="PRIORITIZED",
            pickup_deadline=source.pickup_deadline,
            items=[food_item("vegetarian", 1)],
        )
        db.session.add(other)
        db.session.flush()
        bad = Allocation(
            donation_id=other.id,
            ngo_id=fixture["ngos"]["full"],
            status="PENDING",
            distance_km=1,
            matching_score=0.5,
        )
        bad.items.append(
            AllocationItem(
                donation_item_id=source.items[0].id,
                allocated_meals=1,
                allocated_quantity_kg="0.25",
            )
        )
        db.session.add(bad)
        db.session.commit()
        expect_error(
            lambda: allocate_donation(actor(owner), d),
            ConflictError,
            "Cross-donation item ownership corruption blocks initial allocation",
        )
    with scenario(connection):
        donor = db.session.get(DonorProfile, fixture["donor_id"])
        donor.is_verified = False
        db.session.commit()
        api(client, "POST", f"{PREFIX}/donations/{d}", owner, 403, {})


def verify_end_to_end(app, connection, fixture):
    with scenario(connection):
        client = app.test_client()
        admin = fixture["admin_user"]
        donation = db.session.get(Donation, fixture["donation_id"])
        from app.models import Address

        city_id = db.session.get(Address, donation.pickup_address_id).city_id
        created = []
        for role, beneficiaries, latitude in (
            ("DONOR", 0, 10.0),
            ("NGO", 30, 10.001),
            ("NGO", 40, 10.002),
        ):
            password = secrets.token_hex(16) + "Aa1!"
            email = f"stage7-{uuid4().hex}@foodbridge.example"
            body = {
                "full_name": "Stage Seven Verification",
                "email": email,
                "password": password,
                "role": role,
                "organization_name": "Stage Seven NGO",
                "donor_type": "restaurant",
                "ngo_type": "community_kitchen",
                "beneficiary_group": "general",
                "daily_capacity_meals": 100,
                "current_beneficiaries": beneficiaries,
                "accepted_food_categories": ["vegetarian", "vegan"],
            }
            if role == "DONOR":
                body = {
                    key: body[key]
                    for key in (
                        "full_name",
                        "email",
                        "password",
                        "role",
                        "organization_name",
                        "donor_type",
                    )
                }
            else:
                body.pop("donor_type")
            registered = api(
                client, "POST", "/api/v1/auth/register", expected=201, body=body
            )
            identity = UUID(registered["id"])
            api(
                client,
                "POST",
                "/api/v1/locations/addresses",
                identity,
                201,
                {
                    "city_id": str(city_id),
                    "address_line": "Stage seven synthetic address",
                    "latitude": latitude,
                    "longitude": 10.0,
                },
            )
            api(
                client,
                "PATCH",
                f"/api/v1/admin/profiles/{identity}/verify",
                admin,
                body={"is_verified": True},
            )
            logged_in = api(
                client,
                "POST",
                "/api/v1/auth/login",
                body={"email": email, "password": password},
            )
            check(
                bool(logged_in["access_token"]),
                "Registered user authenticates with real password hashing",
            )
            created.append(identity)
        now = datetime.now(UTC)
        items = []
        for category, meals in (("vegetarian", 60), ("vegan", 40)):
            i = food_item(category, meals)
            items.append(
                {
                    "food_type": i.food_type,
                    "food_category": i.food_category,
                    "quantity_kg": format(i.quantity_kg, ".2f"),
                    "meal_count": i.meal_count,
                    "prepared_at": i.prepared_at.isoformat(),
                    "usable_until": i.usable_until.isoformat(),
                    "storage_condition": i.storage_condition,
                    "packaging_type": i.packaging_type,
                }
            )
        result = api(
            client,
            "POST",
            "/api/v1/donations",
            created[0],
            201,
            {"pickup_deadline": (now + timedelta(hours=2)).isoformat(), "items": items},
        )
        d = UUID(result["id"])
        urgency = api(
            client, "POST", f"/api/v1/predictions/urgency/{d}", created[0], 201
        )
        check(
            urgency["donation_status"] == "PRIORITIZED"
            and urgency["model_version"] == "foodbridge_urgency_v1_scaled",
            "Created donation uses actual urgency inference and becomes PRIORITIZED",
        )
        result = api(client, "POST", f"{PREFIX}/donations/{d}", created[0], 201, {})
        check(
            result["outcome"] == "PARTIAL"
            and result["newly_allocated_meals"] == 70
            and result["remaining_meals"] == 30
            and len(result["allocations"]) == 2,
            "Registration-to-allocation flow distributes 70 meals to two NGOs with explicit residual 30",
        )
        for index, a in enumerate(result["allocations"]):
            ngo_user = db.session.get(NGOProfile, UUID(a["ngo_id"])).user_id
            api(client, "GET", f"{PREFIX}/{a['id']}", ngo_user)
            response = api(
                client,
                "POST",
                f"{PREFIX}/{a['id']}/{'accept' if index == 0 else 'reject'}",
                ngo_user,
                body={},
            )
        check(
            response["donation_status"] == "ACCEPTED",
            "End-to-end NGO responses aggregate donation lifecycle",
        )
        check(
            resolve_remaining_donation_supply(d)["allocated_meals"] == 70,
            "End-to-end rejection preserves conservative source accounting",
        )


@contextmanager
def disposable_fixture_lifecycle():
    """Committed concurrency fixtures are allowed ONLY in the marked test DB."""
    if os.getenv("FOODBRIDGE_DISPOSABLE_DB") != "1" or db.engine.url.database not in {
        "foodbridge_ci",
        "foodbridge_allocation_test",
    }:
        raise RuntimeError(
            "Concurrency verification requires an explicitly marked disposable test database"
        )
    db.session.remove()
    with db.engine.connect() as conn:
        before = database_snapshot(conn)
        ids = {
            table.name: set(conn.execute(select(table.c.id)).scalars())
            for table in db.metadata.sorted_tables
        }
    try:
        yield
    finally:
        db.session.remove()
        for table in reversed(db.metadata.sorted_tables):
            current = set(db.session.execute(select(table.c.id)).scalars())
            own = current - ids[table.name]
            if own:
                db.session.execute(delete(table).where(table.c.id.in_(own)))
        db.session.commit()
        db.session.remove()
        with db.engine.connect() as conn:
            check(
                database_snapshot(conn) == before,
                "Committed disposable fixtures cleaned; original records unchanged",
            )


def verify_concurrency(app):
    for mode in ("duplicate", "shared-capacity", "inventory-race", "lock-timeout"):
        with disposable_fixture_lifecycle():
            fixture = setup_fixtures()
            d = fixture["donation_id"]
            target = fixture["ngos"]["full"]
            for name, pk in fixture["ngos"].items():
                profile = db.session.get(NGOProfile, pk)
                profile.is_active = name == "full"
            profile = db.session.get(NGOProfile, target)
            profile.current_beneficiaries = profile.daily_capacity_meals = 100
            source = db.session.get(Donation, d)
            second = Donation(
                donor_id=fixture["other_donor_id"],
                pickup_address_id=source.pickup_address_id,
                status="CREATED",
                pickup_deadline=datetime.now(UTC) + timedelta(hours=2),
                items=[food_item("vegetarian", 100)],
            )
            db.session.add(second)
            db.session.flush()
            second_id = second.id
            predict_donation_urgency(second_id, apply_lifecycle=True)
            db.session.commit()
            db.session.remove()
            barrier = Barrier(2)

            def worker(
                index,
                *,
                fixture=fixture,
                mode=mode,
                d=d,
                second_id=second_id,
                barrier=barrier,
                target=target,
            ):
                with app.app_context():
                    db.session.execute(text("SET LOCAL lock_timeout='5s'"))
                    db.session.execute(text("SET LOCAL statement_timeout='20s'"))
                    pid = db.session.scalar(select(db.func.pg_backend_pid()))
                    user_id = (
                        fixture["donor_user"]
                        if index == 0 or mode == "duplicate"
                        else fixture["other_donor_user"]
                    )
                    if mode == "inventory-race" and index == 1:
                        user_id = fixture["ngo_users"]["full"]
                    user = actor(user_id)
                    # Intentionally preload stale identity-map candidates before
                    # contention; writer services must refresh locked rows.
                    db.session.get(
                        Donation, d if index == 0 or mode == "duplicate" else second_id
                    )
                    db.session.get(NGOProfile, target)
                    barrier.wait(timeout=5)
                    try:
                        if mode == "inventory-race" and index == 1:
                            result = create_inventory(
                                user,
                                {
                                    "food_category": "vegetarian",
                                    "available_meals": 10,
                                    "quantity_kg": "2.50",
                                    "expires_at": (
                                        datetime.now(UTC) + timedelta(hours=3)
                                    ).isoformat(),
                                },
                            )
                        else:
                            result = allocate_donation(
                                user,
                                d if index == 0 or mode == "duplicate" else second_id,
                                candidate_limit=100,
                            )
                        return pid, "ok", result
                    except ConflictError:
                        return pid, "conflict", None

            holder = db.engine.connect() if mode == "lock-timeout" else None
            try:
                if holder is not None:
                    holder.execute(
                        select(NGOProfile.id)
                        .where(NGOProfile.id == target)
                        .with_for_update()
                    )
                with ThreadPoolExecutor(max_workers=2) as executor:
                    futures = [executor.submit(worker, i) for i in (0, 1)]
                    results = [future.result(timeout=30) for future in futures]
            finally:
                if holder is not None:
                    holder.rollback()
                    holder.close()
            check(
                results[0][0] != results[1][0],
                f"{mode}: independent PostgreSQL backend connections",
            )
            db.session.remove()
            demand = resolve_effective_demand(target)
            check(
                demand["total_covered_meals"] <= 100,
                f"{mode}: concurrent writers do not exceed NGO capacity",
            )
            if mode == "duplicate":
                check(
                    sorted(r[1] for r in results) == ["conflict", "ok"],
                    "Concurrent duplicate request commits exactly one initial batch",
                )
                count = db.session.scalar(
                    select(db.func.count())
                    .select_from(Allocation)
                    .where(Allocation.donation_id == d)
                )
                check(
                    count == 1,
                    "Concurrent duplicate creates exactly one allocation header",
                )
            elif mode == "shared-capacity":
                check(
                    all(r[1] == "ok" for r in results)
                    and sum(r[2]["newly_allocated_meals"] for r in results) == 50,
                    "Different donations serialize on shared NGO and reserve only remaining 50 meals",
                )
            elif mode == "inventory-race":
                check(
                    results[0][1] == "ok"
                    and results[0][2]["newly_allocated_meals"] in (40, 50),
                    "Inventory/reservation race either reduces the plan or rejects excess stock",
                )
            else:
                check(
                    all(r[1] == "conflict" for r in results),
                    "Bounded lock timeouts return retryable conflicts",
                )
                count = db.session.scalar(
                    select(db.func.count())
                    .select_from(Allocation)
                    .where(Allocation.donation_id.in_((d, second_id)))
                )
                check(
                    count == 0,
                    "Lock timeout rolls back both attempted batches without partial headers",
                )


def main():
    global passed, failed
    passed = failed = 0
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--concurrency",
        action="store_true",
        help="also exercise committed fixtures in a marked disposable database",
    )
    args = parser.parse_args()
    try:
        app = create_app(
            config_overrides={"LOG_LEVEL": "WARNING", "RATELIMIT_ENABLED": False}
        )
        with app.app_context():
            if args.concurrency and (
                os.getenv("FOODBRIDGE_DISPOSABLE_DB") != "1"
                or db.engine.url.database
                not in {"foodbridge_ci", "foodbridge_allocation_test"}
            ):
                raise RuntimeError(
                    "Refusing concurrency fixtures outside a marked disposable test database"
                )
            with rollback_database() as connection:
                fixture = setup_fixtures()
                verify_reservations_and_api(app, connection, fixture)
                verify_engine_cases(app, connection, fixture)
                verify_end_to_end(app, connection, fixture)
            if args.concurrency:
                verify_concurrency(app)
            else:
                print(
                    "Concurrency: NOT RUN (requires --concurrency in a marked disposable database)"
                )
    except (SQLAlchemyError, RuntimeError, AssertionError, KeyError, ValueError) as exc:
        check(
            False,
            f"Verification aborted: {type(exc).__name__}; inspect preceding check (credentials suppressed)",
        )
    print(f"Passed: {passed}\nFailed: {failed}\nTotal:  {passed + failed}")
    if not failed:
        print(
            "STATUS: ALLOCATION_ENGINE_VERIFIED"
            if args.concurrency
            else "STATUS: ALLOCATION_ROLLBACK_AND_API_VERIFIED"
        )
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
