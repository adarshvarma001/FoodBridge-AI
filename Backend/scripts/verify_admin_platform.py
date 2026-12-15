"""Administration aggregates, scope and concurrent account updates on disposable PostGIS."""

import argparse
from datetime import UTC, datetime, time, timedelta
from uuid import uuid4

from sqlalchemy import func, select, text

from app import create_app
from app.extensions import db
from app.ml.features import IST
from app.models import AgentExecution, Donation, Notification
from app.modules.admin.management import set_account_status
from app.modules.admin.reporting import dashboard_summary, impact_report
from app.modules.delivery import services as delivery
from scripts import verify_allocation as verification
from scripts.verify_allocation import (
    actor,
    api,
    check,
    disposable_fixture_lifecycle,
    rollback_database,
    setup_fixtures,
)
from scripts.verify_delivery import accepted, delivery_id, progress, race, volunteers
from scripts.verify_matching import database_snapshot

BASE = "/api/v1/admin"


def _status(client, admin, target, active, expected=200):
    return api(
        client,
        "PATCH",
        f"{BASE}/users/{target}/status",
        admin,
        expected,
        {"is_active": active},
    )


def verify_management(client, fixture, people, allocations):
    admin, owner, other = (
        fixture[key] for key in ("admin_user", "donor_user", "other_donor_user")
    )
    for role in (owner, fixture["ngo_users"]["full"], people[0][1]):
        api(client, "GET", f"{BASE}/reports/impact", role, 403)
    api(client, "GET", f"{BASE}/users", None, 401)
    result = api(
        client, "GET", f"{BASE}/users?role=DONOR&search=Other&per_page=1", admin
    )
    check(
        len(result["users"]) == 1
        and result["users"][0]["id"] == str(other)
        and result["users"][0]["is_verified"] is True,
        "Account search, role and pagination",
    )
    result = api(client, "GET", f"{BASE}/users/{owner}", admin)
    check(
        result["profile"]["is_verified"]
        and result["profile"]["address"]["address_line"]
        and "password_hash" not in str(result),
        "Scoped detail omits credentials",
    )
    api(client, "GET", f"{BASE}/users?is_active=false", admin)
    api(client, "GET", f"{BASE}/ngos?is_verified=true&per_page=1", admin)
    api(client, "GET", f"{BASE}/volunteers?is_available=true&per_page=1", admin)
    pending = api(client, "GET", f"{BASE}/profiles/pending", admin)["counts"]
    stats = api(client, "GET", f"{BASE}/dashboard/summary", admin)["users"]["profiles"]
    check(
        pending["total"] == sum(profile["pending"] for profile in stats.values()),
        "Dashboard pending counts match the active verification queue",
    )
    _status(client, admin, admin, False, 409)
    other_admin = next(
        row["id"]
        for row in api(client, "GET", f"{BASE}/users?role=ADMIN", admin)["users"]
        if row["id"] != str(admin)
    )
    _status(client, admin, other_admin, False, 409)
    _status(client, admin, owner, False, 409)
    _status(client, admin, allocations[0][1], False, 409)
    _status(client, admin, other, False)
    check(
        not _status(client, admin, other, False)["changed"],
        "Repeated deactivation does not change state",
    )
    _status(client, admin, other, True)
    idle_volunteer = people[-1][1]
    _status(client, admin, idle_volunteer, False)
    _status(client, admin, idle_volunteer, True)
    profile = api(client, "GET", f"{BASE}/users/{idle_volunteer}", admin)["profile"]
    check(
        not profile["is_verified"] and not profile["is_available"],
        "Reactivation does not verify the profile or opt volunteers into dispatch",
    )
    check(
        db.session.scalar(
            select(func.count())
            .select_from(Notification)
            .where(
                Notification.user_id == other,
                Notification.notification_type == "ACCOUNT_DEACTIVATED",
            )
        )
        == 1,
        "Only committed status changes notify the account owner",
    )


def verify_reports(client, fixture, people, allocations):
    admin, owner, donation_id = (
        fixture[key] for key in ("admin_user", "donor_user", "donation_id")
    )
    detail_path = f"{BASE}/donations/{donation_id}"
    report = api(client, "GET", detail_path, admin)
    check(
        (
            report["donated_meals"],
            report["allocated_meals"],
            report["confirmed_meals"],
            report["unallocated_kg"],
        )
        == (100, 95, 0, "1.25"),
        "Initial allocation excludes unconfirmed food from impact",
    )
    check(
        sum(item["meal_count"] for item in report["items"]) == 100
        and sum(item["quantity_kg"] for item in report["items"]) == 25
        and report["donor"]["full_name"] == actor(owner).full_name,
        "Admin donation detail includes authorized donor and original food items",
    )
    exceptions = api(
        client,
        "GET",
        f"{BASE}/monitoring/exceptions?category=UNASSIGNED_ACCEPTED_ALLOCATION",
        admin,
    )
    check(
        exceptions["pagination"]["total"] == 3,
        "Accepted allocations awaiting volunteers are visible",
    )
    today = datetime.now(IST).date()
    boundary = datetime.combine(today, time.min, IST).astimezone(UTC)
    for row in db.session.scalars(select(Donation)):
        row.created_at = (
            boundary if row.id == donation_id else boundary - timedelta(seconds=1)
        )
    db.session.commit()
    for index, ((allocation, ngo), (profile, user)) in enumerate(
        zip(allocations, people[:3], strict=True)
    ):
        task = delivery_id(delivery.assign_volunteer(actor(owner), allocation, profile))
        if index == 0:
            _status(client, admin, user, False, 409)
        progress(task, user)
        delivery.update_delivery(actor(ngo), task, "confirm")
    daily = f"start_date={today}&end_date={today}"
    report = api(client, "GET", f"{BASE}/reports/impact?{daily}", admin)
    check(
        [
            report[key]
            for key in (
                "donated_meals",
                "donated_kg",
                "allocated_meals",
                "confirmed_meals",
                "confirmed_kg",
                "unallocated_meals",
                "unallocated_kg",
            )
        ]
        == [100, "25.00", 95, 95, "23.75", 5, "1.25"],
        "Multi-NGO impact preserves 95 confirmed meals and 5 unallocated without multiplying rows",
    )
    check(
        report["allocation_coverage_percent"]
        == report["confirmed_redistribution_percent"]
        == 95,
        "Impact denominators use original donated meals",
    )
    day = report["trends"]["days"][0]
    detail = api(client, "GET", detail_path, admin)
    check(
        all(
            row["delivery"]["status"] == "CONFIRMED" and row["delivery"]["confirmed_at"]
            for row in detail["allocations"]
        ),
        "Donation detail displays all confirmed receipt timestamps",
    )
    check(
        (
            day["donations_created"],
            day["meals_donated"],
            day["meals_confirmed"],
            day["deliveries_confirmed"],
        )
        == (1, 100, 95, 3),
        "IST boundary is inclusive and receipt events aggregate separately",
    )
    empty = api(
        client,
        "GET",
        f"{BASE}/reports/impact?start_date=2000-01-01&end_date=2000-01-02",
        admin,
    )
    check(
        empty["donated_meals"] == 0
        and empty["allocation_coverage_percent"] is None
        and all(
            day["meals_confirmed"] == day["donations_created"] == 0
            for day in empty["trends"]["days"]
        ),
        "Empty date windows return zero-filled days and undefined ratios",
    )
    api(
        client,
        "GET",
        f"{BASE}/dashboard/trends?start_date=2000-01-01&end_date=2002-01-01",
        admin,
        422,
    )
    api(client, "GET", f"{BASE}/donations?status=COMPLETED&per_page=1", admin)
    summary = api(client, "GET", f"{BASE}/dashboard/summary", admin)
    check(
        summary["logistics"]["confirmed_receipts"] == 3
        and summary["donations"]["confirmed_meals"] == 95,
        "Dashboard totals reconcile with confirmed receipts",
    )
    logistics = api(client, "GET", f"{BASE}/reports/logistics", admin)
    check(
        logistics["success_rate_percent"] == 100
        and logistics["average_assignment_to_pickup_seconds"] is not None
        and logistics["average_pickup_to_delivery_seconds"] is not None,
        "Logistics rate and actual timestamp duration are reported",
    )


def verify_agents(client, fixture):
    admin, owner, donation_id = (
        fixture[key] for key in ("admin_user", "donor_user", "donation_id")
    )
    workflow_id = uuid4()
    old = datetime.now(UTC) - timedelta(hours=1)
    db.session.add_all(
        [
            AgentExecution(
                id=workflow_id,
                workflow_id=workflow_id,
                donation_id=donation_id,
                initiating_user_id=owner,
                agent_name="orchestrator",
                action="workflow",
                status="RUNNING",
                created_at=old,
            ),
            AgentExecution(
                workflow_id=uuid4(),
                donation_id=donation_id,
                initiating_user_id=owner,
                agent_name="orchestrator",
                action="workflow",
                status="COMPLETED",
                token_usage={"prompt_tokens": 100, "completion_tokens": 10},
                execution_time_ms=20,
            ),
            AgentExecution(
                workflow_id=workflow_id,
                donation_id=donation_id,
                initiating_user_id=owner,
                agent_name="urgency",
                action="predict_urgency",
                status="FAILED",
                error_category="PRIVATE_PROVIDER_MARKER",
                execution_time_ms=10,
            ),
        ]
    )
    db.session.commit()
    report = api(client, "GET", f"{BASE}/reports/agents", admin)
    check(
        report["workflow_total"] == 2
        and report["tool_action_total"] == 1
        and report["recorded_input_tokens"] == 100
        and report["average_execution_ms"] == 15,
        "Agent counts separate workflows and tools, and report usage and durations",
    )
    check(
        report["failure_categories"] == {"UNKNOWN_ERROR": 1}
        and "PRIVATE_PROVIDER_MARKER" not in str(report),
        "Provider category details are sanitized",
    )
    executions = api(
        client,
        "GET",
        "/api/v1/agents/executions?action=predict_urgency&status=FAILED",
        admin,
    )
    check(
        executions["pagination"]["total"] == 1
        and executions["executions"][0]["error_category"] == "UNKNOWN_ERROR",
        "Execution action and status filters are applied together with safe output",
    )
    api(client, "GET", "/api/v1/agents/executions?action=unknown", admin, 422)
    path = f"{BASE}/monitoring/exceptions?category=POTENTIALLY_STALLED_WORKFLOW"
    key = int.from_bytes(donation_id.bytes[:8], "big", signed=True)
    with db.engine.connect().execution_options(isolation_level="AUTOCOMMIT") as lock:
        lock.execute(text("SELECT pg_advisory_lock(:key)"), {"key": key})
        try:
            check(
                api(client, "GET", path, admin)["pagination"]["total"] == 0,
                "An old workflow with an active advisory lock is not flagged",
            )
        finally:
            lock.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": key})
    check(
        api(client, "GET", path, admin)["pagination"]["total"] == 1,
        "Unlocked old workflow is potentially stalled without changing its state",
    )


def verify_custody(client, fixture, people, allocations):
    admin, owner = fixture["admin_user"], fixture["donor_user"]
    first, ngo = allocations[0]
    profile, volunteer = people[0]
    task = delivery_id(delivery.assign_volunteer(actor(owner), first, profile))
    delivery.update_delivery(actor(volunteer), task, "pickup")
    delivery.update_delivery(actor(volunteer), task, "fail")
    report = api(client, "GET", f"{BASE}/reports/logistics", admin)
    check(
        report["failed_deliveries"] == report["unresolved_post_pickup_failures"] == 1
        and report["confirmed_receipts"] == 0
        and report["success_rate_percent"] == 0,
        "Post-pickup failures count separately from confirmed delivery",
    )
    rows = api(
        client,
        "GET",
        f"{BASE}/monitoring/exceptions?category=UNRESOLVED_CUSTODY",
        admin,
    )["exceptions"]
    check(
        [row["resource_id"] for row in rows] == [str(task)],
        "Custody monitoring includes the unresolved task",
    )
    _status(client, admin, volunteer, False, 409)
    _status(client, admin, ngo, False, 409)


def verify_concurrency(app):
    with disposable_fixture_lifecycle():
        fixture = setup_fixtures()
        admin, target = fixture["admin_user"], fixture["other_donor_user"]
        results = race(
            app, [lambda: set_account_status(actor(admin), target, is_active=False)] * 2
        )
        check(
            sorted(row["changed"] for row in results) == [False, True],
            "Concurrent requests commit one account change",
        )
        check(
            db.session.scalar(
                select(func.count())
                .select_from(Notification)
                .where(
                    Notification.user_id == target,
                    Notification.notification_type == "ACCOUNT_DEACTIVATED",
                )
            )
            == 1,
            "Concurrent account deactivation emits one notice",
        )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--empty",
        action="store_true",
        help="Check an already migrated, empty test database",
    )
    args = parser.parse_args()
    app = create_app(config_overrides={"LOG_LEVEL": "WARNING"})
    with app.app_context():
        if args.empty:
            assert db.session.scalar(select(func.count()).select_from(Donation)) == 0
            summary = dashboard_summary()
            check(
                summary["users"]["total"]
                == summary["donations"]["total"]
                == summary["agents"]["total"]
                == 0
                and summary["logistics"]["success_rate_percent"] is None,
                "Empty database summary",
            )
            report = impact_report({})
            check(
                report["donated_meals"] == 0
                and report["confirmed_redistribution_percent"] is None
                and len(report["trends"]["days"]) == 30,
                "Empty database impact and trends",
            )
            return int(bool(verification.failed))
        with rollback_database() as conn:
            fixture = setup_fixtures()
            people = volunteers()
            allocations = accepted(fixture)
            client = app.test_client()
            verify_management(client, fixture, people, allocations)
            with verification.scenario(conn):
                verify_custody(client, fixture, people, allocations)
            verify_reports(client, fixture, people, allocations)
            verify_agents(client, fixture)
            db.session.remove()
            before = database_snapshot(conn)
            for path in (
                "dashboard/summary",
                "reports/logistics",
                "monitoring/exceptions",
                "users",
                "donations",
            ):
                api(client, "GET", f"{BASE}/{path}", fixture["admin_user"])
            db.session.remove()
            check(
                before == database_snapshot(conn),
                "Reports and monitoring do not mutate any application row",
            )
        verify_concurrency(app)
    print(
        f"Admin platform checks: {verification.passed} passed, {verification.failed} failed"
    )
    return int(bool(verification.failed))


if __name__ == "__main__":
    raise SystemExit(main())
