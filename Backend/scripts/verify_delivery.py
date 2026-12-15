"""Exercise real PostGIS delivery contracts on a disposable database."""

import os
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from threading import Barrier
from unittest.mock import patch
from uuid import UUID, uuid4

from geoalchemy2.elements import WKTElement
from sqlalchemy import func, select

from app import create_app
from app.core.exceptions import (
    ConflictError,
    NotFoundError,
    ValidationError,
)
from app.extensions import db
from app.models import (
    Address,
    AgentExecution,
    Allocation,
    DeliveryTask,
    Donation,
    NGOInventory,
    User,
    VolunteerProfile,
)
from app.modules.agents.tools import DonationTools
from app.modules.allocation.demand import resolve_effective_demand
from app.modules.allocation.services import allocate_donation, respond_to_allocation
from app.modules.delivery import services
from app.modules.donations.services import donation_item_to_input
from app.modules.volunteers.services import update_volunteer_profile
from scripts import verify_allocation as verify
from scripts.verify_agents import calls
from scripts.verify_allocation import (
    actor,
    api,
    check,
    disposable_fixture_lifecycle,
    expect_error,
    rollback_database,
    scenario,
    setup_fixtures,
)


def volunteers(*, isolate_ranking=True):
    # Seeded demo volunteers are unrelated to the expected ranking in this fixture.
    if isolate_ranking:
        for profile in db.session.scalars(select(VolunteerProfile)):
            profile.is_available = False
    result = []
    for latitude, capacity, verified in (
        (0, 30, True),
        (0, 30, True),
        (0.01, 30, True),
        (0, 1, True),
        (0, 30, False),
    ):
        user = User(
            full_name="Delivery fixture",
            email=f"{uuid4()}@foodbridge.example",
            role="VOLUNTEER",
            password_hash="unused-fixture",
            is_active=True,
        )
        db.session.add(user)
        db.session.flush()
        profile = VolunteerProfile(
            user_id=user.id,
            vehicle_type="two_wheeler",
            vehicle_capacity_kg=Decimal(capacity),
            is_verified=verified,
            is_available=True,
            current_location=WKTElement(f"POINT(0 {latitude})", srid=4326),
        )
        db.session.add(profile)
        db.session.flush()
        result.append((profile.id, user.id))
    db.session.commit()
    return result


def accepted(fixture):
    donation, donor = fixture["donation_id"], fixture["donor_user"]
    result = allocate_donation(actor(donor), donation)
    by_ngo = {
        value: fixture["ngo_users"][name] for name, value in fixture["ngos"].items()
    }
    rows = [
        (UUID(row["id"]), by_ngo[UUID(row["ngo_id"])]) for row in result["allocations"]
    ]
    for allocation, ngo in rows:
        respond_to_allocation(actor(ngo), allocation, accept=True)
    return rows


def delivery_id(result):
    return UUID(result["delivery"]["id"])


def stock_count():
    return db.session.scalar(select(func.count()).select_from(NGOInventory))


def progress(task, volunteer):
    for action in ("pickup", "transit", "deliver"):
        services.update_delivery(actor(volunteer), task, action)


def verify_flow(app, connection, fixture):
    with scenario(connection):
        people = volunteers()
        allocations = accepted(fixture)
        owner, other = fixture["donor_user"], fixture["other_donor_user"]
        first, ngo = allocations[0]
        path = f"/api/v1/deliveries/allocations/{first}"
        client = app.test_client()
        api(client, "GET", f"{path}/candidates", None, 401)
        api(client, "GET", f"{path}/candidates", other, 404)
        candidates = api(client, "GET", f"{path}/candidates", owner)["candidates"]
        nearest = sorted(people[:2])
        check(
            [row["volunteer_id"] for row in candidates]
            == [str(row[0]) for row in [*nearest, people[2]]],
            "Geographical ranking, UUID ties, capacity and verification",
        )
        check(
            candidates[0]["volunteer_to_pickup_km"] == 0
            and candidates[0]["pickup_to_ngo_km"] > 0,
            "Real PostGIS measures both straight-line legs",
        )
        context = DonationTools(owner, fixture["donation_id"])
        check(
            context.execute("discover_volunteers", {})["eligible_volunteer_count"] == 3,
            "Authorized logistics tool returns only compact availability",
        )
        expect_error(
            lambda: DonationTools(other, fixture["donation_id"]).execute(
                "inspect_logistics", {}
            ),
            NotFoundError,
            "Logistics tools enforce donor ownership",
        )
        expect_error(
            lambda: context.execute(
                "assign_volunteer", {"volunteer_id": str(nearest[0][0])}
            ),
            ValidationError,
            "Logistics tools reject model-supplied identities",
        )
        direct = api(client, "POST", f"{path}/assign", owner, 201, {})
        task = delivery_id(direct)
        expect_error(
            lambda: update_volunteer_profile(
                actor(nearest[0][1]), {"vehicle_capacity_kg": Decimal(1)}
            ),
            ConflictError,
            "Active volunteers cannot reduce carrying capacity",
        )
        api(client, "POST", f"{path}/assign", owner, 409, {})
        new = services.assign_volunteer(
            actor(owner), first, nearest[1][0], reassign=True
        )
        check(
            delivery_id(new) == task,
            "Pre-pickup reassignment preserves delivery identity",
        )
        task_path = f"/api/v1/deliveries/{task}"
        api(client, "GET", task_path, nearest[0][1], 404)
        api(client, "POST", f"{task_path}/confirm", owner, 403, {})
        api(client, "POST", f"{task_path}/deliver", nearest[1][1], 409, {})
        api(client, "POST", f"{task_path}/pickup", nearest[1][1], 200, {})
        api(client, "POST", f"{task_path}/pickup", nearest[1][1], 409, {})
        expect_error(
            lambda: services.assign_volunteer(
                actor(owner), first, people[2][0], reassign=True
            ),
            ConflictError,
            "Reassignment is rejected after pickup",
        )
        for action in ("transit", "deliver"):
            api(client, "POST", f"{task_path}/{action}", nearest[1][1], 200, {})
        inventory_before = stock_count()
        allocation = db.session.get(Allocation, first)
        ngo_id, count = allocation.ngo_id, len(allocation.items)
        demand_before = resolve_effective_demand(ngo_id)
        with patch.object(
            services, "_aggregate", side_effect=ConflictError("Injected failure")
        ):
            expect_error(
                lambda: services.update_delivery(actor(ngo), task, "confirm"),
                ConflictError,
                "Failed confirmation rolls back after the inventory flush",
            )
        check(
            stock_count() == inventory_before
            and db.session.get(DeliveryTask, task).status == "DELIVERED",
            "Failed transfer leaves inventory and delivery unchanged",
        )
        received = api(client, "POST", f"{task_path}/confirm", ngo, 200, {})
        check(
            received["status"] == "CONFIRMED"
            and received["donation_status"] != "COMPLETED",
            "Confirmed receipt does not finish an outstanding multi-NGO donation",
        )
        demand_after = resolve_effective_demand(ngo_id)
        check(
            stock_count() == inventory_before + count
            and demand_after["total_covered_meals"]
            == demand_before["total_covered_meals"]
            and demand_after["incoming_reserved_meals"]
            < demand_before["incoming_reserved_meals"],
            "Inventory batches replace the reservation without doubling capacity",
        )
        api(client, "POST", f"{task_path}/confirm", ngo, 409, {})
        history = api(client, "GET", f"{task_path}/events", owner)
        check(
            [event["status"] for event in history["events"]]
            == [
                "ASSIGNED",
                "ASSIGNED",
                "PICKED_UP",
                "IN_TRANSIT",
                "DELIVERED",
                "CONFIRMED",
            ],
            "Delivery event history includes reassignment and genuine actions",
        )
        failed = delivery_id(
            services.assign_volunteer(actor(owner), allocations[1][0], nearest[0][0])
        )
        services.update_delivery(actor(nearest[0][1]), failed, "pickup")
        services.update_delivery(actor(nearest[0][1]), failed, "fail")
        check(
            db.session.get(Allocation, allocations[1][0]).status == "IN_DELIVERY",
            "Post-pickup failure does not release ambiguous food reservations",
        )
        last = delivery_id(
            services.assign_volunteer(actor(owner), allocations[2][0], people[2][0])
        )
        progress(last, people[2][1])
        result = services.update_delivery(actor(allocations[2][1]), last, "confirm")
        check(
            result["donation_status"] == "FAILED"
            and db.session.get(DeliveryTask, task).status == "CONFIRMED",
            "Mixed deliveries retain confirmed receipts and close the parent as failed",
        )
        check(
            services.logistics_status(actor(owner), fixture["donation_id"])[
                "remaining_meals"
            ]
            == 5,
            "Unallocated residual remains explicit",
        )


def verify_expiry(connection, fixture):
    with scenario(connection):
        owner = fixture["donor_user"]
        allocate_donation(actor(owner), fixture["donation_id"])
        donation = db.session.get(Donation, fixture["donation_id"])
        donation.pickup_deadline = datetime.now(UTC) - timedelta(seconds=1)
        db.session.commit()
        result = services.expire_pending_allocations(actor(owner), donation.id)
        check(
            result == {"expired_allocations": 3, "donation_status": "EXPIRED"},
            "Expired pending reservations close without redistribution",
        )
    with scenario(connection):
        people = volunteers()
        allocation, _ = accepted(fixture)[0]
        owner = fixture["donor_user"]
        task = delivery_id(
            services.assign_volunteer(actor(owner), allocation, people[0][0])
        )
        donation = db.session.get(Donation, fixture["donation_id"])
        donation.pickup_deadline = datetime.now(UTC) - timedelta(seconds=1)
        db.session.commit()
        expect_error(
            lambda: services.update_delivery(actor(people[0][1]), task, "pickup"),
            ConflictError,
            "Expired food cannot be collected",
        )


def verify_completion(app, connection, fixture):
    with scenario(connection):
        people = volunteers()
        original = db.session.get(Donation, fixture["donation_id"])
        city_id = db.session.get(Address, original.pickup_address_id).city_id
        items = [donation_item_to_input(item) for item in original.items]
        client = app.test_client()
        admin = fixture["admin_user"]
        email = f"end-to-end-{uuid4().hex}@foodbridge.example"
        password = f"Test-{uuid4().hex}!"
        registered = api(
            client,
            "POST",
            "/api/v1/auth/register",
            expected=201,
            body={
                "full_name": "End-to-end fixture donor",
                "email": email,
                "password": password,
                "role": "DONOR",
                "donor_type": "restaurant",
                "organization_name": "Verification fixture",
            },
        )
        owner = UUID(registered["id"])
        api(
            client,
            "POST",
            "/api/v1/locations/addresses",
            owner,
            201,
            {
                "city_id": str(city_id),
                "address_line": "Synthetic verification pickup",
                "latitude": 0.0,
                "longitude": 0.0,
            },
        )
        api(
            client,
            "PATCH",
            f"/api/v1/admin/profiles/{owner}/verify",
            admin,
            200,
            {"is_verified": True},
        )
        login = api(
            client,
            "POST",
            "/api/v1/auth/login",
            body={"email": email, "password": password},
        )
        response = client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {login['access_token']}"},
        )
        check(
            response.status_code == 200
            and response.get_json()["data"]["id"] == str(owner),
            "Registered and verified donor authenticates with the actual login token",
        )
        before_dashboard = api(client, "GET", "/api/v1/admin/dashboard/summary", admin)
        before_impact = api(client, "GET", "/api/v1/admin/reports/impact", admin)
        created = api(
            client,
            "POST",
            "/api/v1/donations",
            owner,
            201,
            {
                "pickup_deadline": (datetime.now(UTC) + timedelta(hours=2)).isoformat(),
                "notes": "PRIVATE_FIXTURE_NOTES",
                "items": items,
            },
        )
        donation_id = UUID(created["id"])
        responses = iter(
            [
                calls("predict_urgency"),
                calls("evaluate_demand", "rank_candidates"),
                calls("allocate_donation"),
                calls(),
            ]
        )

        def mock_completion(messages, *, tools):
            assert "PRIVATE_FIXTURE_NOTES" not in str(messages)
            response = next(responses)
            response["usage"] = {"prompt_tokens": 12, "completion_tokens": 3}
            return response

        with patch("app.modules.agents.orchestrator.GroqClient") as sdk:
            sdk.return_value.complete.side_effect = mock_completion
            processed = api(
                client,
                "POST",
                f"/api/v1/agents/donations/{donation_id}/process",
                owner,
                200,
                {},
            )
        check(
            processed["donation_status"] == "ALLOCATED"
            and processed["allocation_summary"]["remaining_meals"] == 5
            and processed["actions"]
            == [
                "predict_urgency",
                "evaluate_demand",
                "rank_candidates",
                "allocate_donation",
            ],
            "Agent workflow uses real inference, demand, PostGIS ranking and allocation from CREATED",
        )
        ngo_users = {
            identity: fixture["ngo_users"][name]
            for name, identity in fixture["ngos"].items()
        }
        rows = db.session.scalars(
            select(Allocation)
            .where(Allocation.donation_id == donation_id)
            .order_by(Allocation.id)
        ).all()
        allocations = [(row.id, ngo_users[row.ngo_id]) for row in rows]
        check(
            sum(item.allocated_meals for row in rows for item in row.items) == 95
            and sum(item.allocated_quantity_kg for row in rows for item in row.items)
            == Decimal("23.75"),
            "Reservation conserves 95 meals and 23.75 kg",
        )
        for allocation, ngo in allocations:
            api(
                client, "POST", f"/api/v1/allocations/{allocation}/accept", ngo, 200, {}
            )
        candidates = api(
            client,
            "GET",
            f"/api/v1/deliveries/allocations/{allocations[0][0]}/candidates",
            owner,
        )
        check(
            len(candidates["candidates"]) == 3,
            "PostGIS discovers the three eligible volunteers",
        )
        waiting = api(
            client,
            "GET",
            "/api/v1/admin/monitoring/exceptions?category=UNASSIGNED_ACCEPTED_ALLOCATION",
            admin,
        )
        check(
            sum(row["donation_id"] == str(donation_id) for row in waiting["exceptions"])
            == 3,
            "Admin sees unassigned allocations before dispatch",
        )
        deliveries = [
            (
                delivery_id(
                    services.assign_volunteer(actor(owner), allocation, person[0])
                ),
                person[1],
                ngo,
            )
            for (allocation, ngo), person in zip(allocations, people[:3], strict=True)
        ]
        for task, volunteer, _ in deliveries:
            progress(task, volunteer)
        ngo_ids = {row.ngo_id for row in rows}
        stock_totals = select(
            func.sum(NGOInventory.available_meals), func.sum(NGOInventory.quantity_kg)
        ).where(NGOInventory.ngo_id.in_(ngo_ids))
        before_meals, before_kg = (
            value or 0 for value in db.session.execute(stock_totals).one()
        )
        for index, (task, _, ngo) in enumerate(deliveries, 1):
            result = services.update_delivery(actor(ngo), task, "confirm")
            check(
                result["donation_status"]
                == ("COMPLETED" if index == 3 else "DELIVERED"),
                f"Parent completion respects all three receipts ({index}/3)",
            )
        after_meals, after_kg = db.session.execute(stock_totals).one()
        status = services.logistics_status(actor(owner), donation_id)
        check(
            after_meals - before_meals == 95
            and after_kg - before_kg == Decimal("23.75")
            and status["remaining_meals"] == 5
            and status["remaining_quantity_kg"] == "1.25",
            "Confirmed inventory and unallocated residual conserve meals and kilograms",
        )
        verify_history(
            client,
            {**fixture, "donor_user": owner},
            donation_id,
            processed["workflow_id"],
        )
        inbox = "/api/v1/notifications"
        results = api(
            client,
            "GET",
            f"{inbox}?notification_type=DONATION_COMPLETED&is_read=false",
            owner,
        )
        notice = results["notifications"][0]
        check(
            results["pagination"]["total"] == 1,
            "The completed donation creates one personal completion notice",
        )
        path = f"{inbox}/{notice['id']}"
        api(client, "GET", path, fixture["other_donor_user"], 404)
        read = api(client, "PATCH", f"{path}/read", owner, 200, {})
        check(read["is_read"], "The donor can mark their completion notice read")
        bulk = api(client, "PATCH", f"{inbox}/read-all", owner, 200, {})
        unread = api(client, "GET", f"{inbox}/unread-count", owner)
        check(
            bulk["updated_count"] > 0 and unread["unread_count"] == 0,
            "The donor can clear their remaining unread notices",
        )
        dashboard = api(client, "GET", "/api/v1/admin/dashboard/summary", admin)
        impact = api(client, "GET", "/api/v1/admin/reports/impact", admin)
        logistics = api(client, "GET", "/api/v1/admin/reports/logistics", admin)
        check(
            dashboard["donations"]["by_status"]["COMPLETED"]
            - before_dashboard["donations"]["by_status"]["COMPLETED"]
            == 1
            and impact["confirmed_meals"] - before_impact["confirmed_meals"] == 95
            and Decimal(impact["confirmed_kg"]) - Decimal(before_impact["confirmed_kg"])
            == Decimal("23.75")
            and impact["unallocated_meals"] - before_impact["unallocated_meals"] == 5
            and logistics["confirmed_receipts"]
            - before_dashboard["logistics"]["confirmed_receipts"]
            == 3,
            "Admin dashboard, impact and logistics reconcile with committed workflow outcomes",
        )
    with scenario(connection):
        people = volunteers()
        allocation, ngo = accepted(fixture)[0]
        owner = fixture["donor_user"]
        task = delivery_id(
            services.assign_volunteer(actor(owner), allocation, people[0][0])
        )
        progress(task, people[0][1])
        before = stock_count()
        donation = db.session.get(Donation, fixture["donation_id"])
        for item in donation.items:
            item.usable_until = datetime.now(UTC) - timedelta(seconds=1)
        db.session.commit()
        expect_error(
            lambda: services.update_delivery(actor(ngo), task, "confirm"),
            ConflictError,
            "Food that expires in transit cannot enter inventory",
        )
        check(stock_count() == before, "Expired receipt leaves inventory unchanged")


def verify_history(client, fixture, donation_id, workflow_id):
    owner, admin = fixture["donor_user"], fixture["admin_user"]
    workflow = db.session.get(AgentExecution, UUID(workflow_id))
    workflow.input_data = {"prompt": "PRIVATE_FIXTURE_SECRET"}
    workflow.output_data = {
        **workflow.output_data,
        "provider_error": "PRIVATE_FIXTURE_SECRET",
    }
    workflow.reasoning_summary = "PRIVATE_FIXTURE_SECRET"
    db.session.commit()
    path = f"/api/v1/agents/donations/{donation_id}/executions"
    detail = f"/api/v1/agents/executions/{workflow_id}"
    for user, code in (
        (None, 401),
        (fixture["other_donor_user"], 404),
        (fixture["ngo_users"]["full"], 403),
    ):
        api(client, "GET", path, user, code)
        api(client, "GET", detail, user, code)
    api(client, "GET", "/api/v1/agents/executions", owner, 403)
    result = api(client, "GET", f"{path}?status=COMPLETED&per_page=2&page=2", owner)
    check(
        result["pagination"]["total"] == 5 and len(result["executions"]) == 2,
        "History filters and paginates five completed records",
    )
    result = api(client, "GET", f"{path}?agent_name=matching", admin)
    check(
        len(result["executions"]) == 1
        and result["executions"][0]["action"] == "rank_candidates",
        "Admin can filter an individual donation by agent",
    )
    detail_result = api(client, "GET", detail, owner)
    check(
        detail_result["workflow_id"] == workflow_id
        and detail_result["token_usage"]["prompt_tokens"] == 48
        and "PRIVATE_FIXTURE_SECRET" not in str(detail_result),
        "History exposes correlation, token counts and observable outcome without private input or raw text",
    )
    admin_results = api(
        client, "GET", "/api/v1/agents/executions?agent_name=orchestrator", admin
    )
    check(
        any(row["id"] == workflow_id for row in admin_results["executions"]),
        "Admin-wide history includes workflow",
    )
    api(client, "GET", f"{path}?status=SECRET", owner, 422)


def race(app, operations):
    barrier = Barrier(2, timeout=8)

    def run(operation):
        with app.app_context():
            barrier.wait()
            try:
                return operation()
            except ConflictError:
                return "CONFLICT"

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(run, operation) for operation in operations]
        return [future.result(timeout=25) for future in futures]


def verify_concurrency(app):
    fixture = setup_fixtures()
    owner = fixture["donor_user"]
    people = volunteers(isolate_ranking=False)
    allocations = accepted(fixture)
    first, ngo = allocations[0]
    results = race(
        app,
        [
            lambda identity=identity: services.assign_volunteer(
                actor(owner), identity, people[0][0]
            )
            for identity, _ in allocations[:2]
        ],
    )
    check(
        sorted(row["outcome"] for row in results) == ["ASSIGNED", "BLOCKED"],
        "Independent connections cannot assign one volunteer twice",
    )
    winner = next(row for row in results if row["outcome"] == "ASSIGNED")
    winner_id = UUID(winner["delivery"]["allocation_id"])
    if winner_id != first:
        ngo = dict(allocations)[winner_id]
    task = delivery_id(winner)
    loser_id = next(
        identity for identity, _ in allocations[:2] if identity != winner_id
    )
    results = race(
        app,
        [
            lambda: services.assign_volunteer(actor(owner), loser_id, people[1][0]),
            lambda: services.assign_volunteer(actor(owner), loser_id, people[2][0]),
        ],
    )
    check(
        sum(row == "CONFLICT" for row in results) == 1,
        "Simultaneous assignment creates one delivery per allocation",
    )
    progress(task, people[0][1])
    quantity = stock_count()
    expected = len(db.session.get(Allocation, winner_id).items)
    db.session.rollback()
    results = race(
        app, [lambda: services.update_delivery(actor(ngo), task, "confirm")] * 2
    )
    check(
        sum(row == "CONFLICT" for row in results) == 1
        and stock_count() == quantity + expected,
        "Independent concurrent confirmations create one set of inventory batches",
    )


def main():
    app = create_app(config_overrides={"LOG_LEVEL": "WARNING"})
    with app.app_context():
        real_name = db.session.scalar(select(func.current_database()))
        db.session.rollback()
        if os.getenv("FOODBRIDGE_DISPOSABLE_DB") != "1" or real_name not in {
            "foodbridge_allocation_test",
            "foodbridge_ci",
        }:
            raise RuntimeError(
                "Delivery concurrency verification requires disposable PostGIS."
            )
        with rollback_database() as connection:
            fixture = setup_fixtures()
            verify_flow(app, connection, fixture)
            verify_expiry(connection, fixture)
            verify_completion(app, connection, fixture)
        with disposable_fixture_lifecycle():
            verify_concurrency(app)
    print(
        f"Delivery integration checks: {verify.passed} passed, {verify.failed} failed"
    )
    return int(bool(verify.failed))


if __name__ == "__main__":
    raise SystemExit(main())
