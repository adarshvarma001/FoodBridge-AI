"""Verify notification transactions, inbox access and concurrency on PostGIS."""

from datetime import UTC, datetime, timedelta
from unittest.mock import patch

from sqlalchemy import func, select

from app import create_app
from app.core.exceptions import ConflictError
from app.extensions import db
from app.models import Allocation, Donation, Notification
from app.modules.admin.services import verify_profile
from app.modules.allocation.services import allocate_donation, respond_to_allocation
from app.modules.delivery import services as delivery
from app.modules.notifications.donation_events import transition_with_notification
from app.modules.notifications.services import create_notification, create_notifications
from scripts import verify_allocation as verification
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
from scripts.verify_delivery import accepted, delivery_id, progress, race, volunteers


def count(event, recipient=None):
    query = (
        select(func.count())
        .select_from(Notification)
        .where(Notification.notification_type == event)
    )
    if recipient is not None:
        query = query.where(Notification.user_id == recipient)
    return db.session.scalar(query)


def verify_inbox(client, fixture):
    owner, stranger, admin = (
        fixture[key] for key in ("donor_user", "other_donor_user", "admin_user")
    )
    base = "/api/v1/notifications"
    prior = count("PROFILE_VERIFIED", stranger)
    create_notifications([stranger, stranger], "PROFILE_VERIFIED")
    check(
        count("PROFILE_VERIFIED", stranger) == prior + 1, "One bulk item per recipient"
    )
    db.session.rollback()
    check(
        count("PROFILE_VERIFIED", stranger) == prior,
        "Caller rollback removes staged notifications",
    )
    for _ in range(2):
        create_notification(owner, "DONATION_PRIORITIZED")
    db.session.commit()
    api(client, "GET", base, None, 401)
    response = api(
        client,
        "GET",
        f"{base}?is_read=false&notification_type=DONATION_PRIORITIZED&per_page=2",
        owner,
    )
    check(
        len(response["notifications"]) == 2 and response["pagination"]["total"] >= 2,
        "Unread/type filters and pagination",
    )
    latest = response["notifications"][0]
    check(
        "user_id" not in latest and "@" not in latest["message"],
        "Inbox returns only fixed event content",
    )
    path = f"{base}/{latest['id']}"
    api(client, "GET", path, stranger, 404)
    api(client, "PATCH", f"{path}/read", stranger, 404, {})
    api(client, "GET", path, admin, 404)
    api(client, "GET", path, owner)
    before = api(client, "GET", f"{base}/unread-count", owner)["unread_count"]
    for _ in range(2):
        check(
            api(client, "PATCH", f"{path}/read", owner, 200, {})["is_read"],
            "Individual mark read is idempotent",
        )
    check(
        api(client, "GET", f"{base}/unread-count", owner)["unread_count"] == before - 1,
        "Repeated read changes count only once",
    )
    check(
        api(client, "PATCH", f"{base}/read-all", owner, 200, {})["updated_count"]
        == before - 1,
        "Bulk read updates only remaining unread notifications",
    )
    check(
        api(client, "PATCH", f"{base}/read-all", owner, 200, {})["updated_count"] == 0,
        "Repeated bulk read has no effect",
    )
    api(client, "GET", f"{base}?notification_type=unknown", owner, 422)


def verify_lifecycle(fixture):
    owner = fixture["donor_user"]
    stranger = fixture["other_donor_user"]
    for _ in range(2):
        verify_profile(stranger, False)
    check(
        count("PROFILE_VERIFICATION_REVOKED", stranger) == 1,
        "Repeated revocation emits once",
    )
    for _ in range(2):
        verify_profile(stranger, True)
    check(
        count("PROFILE_VERIFIED", stranger) == 1, "Repeated profile approval emits once"
    )
    people = volunteers()
    allocations = accepted(fixture)
    check(
        count("ALLOCATION_ACCEPTED", owner) == 3,
        "Each NGO acceptance notifies the donor",
    )
    for identity, ngo in allocations:
        check(
            count("ALLOCATION_CREATED", ngo) == 1,
            "New allocation notifies its assigned NGO",
        )
        expect_error(
            lambda ngo=ngo, identity=identity: respond_to_allocation(
                actor(ngo), identity, accept=True
            ),
            ConflictError,
            "Repeated acceptance is rejected",
        )
    check(count("ALLOCATION_ACCEPTED", owner) == 3, "Rejected repeat adds no notice")
    first, _ = allocations[0]
    task = delivery_id(delivery.assign_volunteer(actor(owner), first, people[0][0]))
    check(
        count("VOLUNTEER_ASSIGNED", people[0][1]) == 1,
        "Assigned volunteer receives a notice",
    )
    delivery.assign_volunteer(actor(owner), first, people[1][0], reassign=True)
    check(
        count("ASSIGNMENT_REMOVED", people[0][1])
        == count("VOLUNTEER_REASSIGNED", people[1][1])
        == 1,
        "Reassignment notifies old and new volunteers once",
    )
    assignments = [(task, people[1][1], allocations[0][1])]
    for (identity, ngo), (profile, user) in zip(
        allocations[1:], (people[0], people[2]), strict=True
    ):
        assignments.append(
            (
                delivery_id(delivery.assign_volunteer(actor(owner), identity, profile)),
                user,
                ngo,
            )
        )
    for identity, volunteer, ngo in assignments:
        progress(identity, volunteer)
        with patch.object(
            delivery, "_aggregate", side_effect=ConflictError("Synthetic rollback")
        ):
            expect_error(
                lambda identity=identity, ngo=ngo: delivery.update_delivery(
                    actor(ngo), identity, "confirm"
                ),
                ConflictError,
                "Injected failure after staging the receipt notification",
            )
        check(
            count("DELIVERY_CONFIRMED", ngo) == 0,
            "Rollback removes the receipt notification",
        )
        delivery.update_delivery(actor(ngo), identity, "confirm")
        check(
            count("DELIVERY_CONFIRMED", ngo) == 1,
            "The assigned NGO receives its receipt notice",
        )
    check(
        all(
            count(event, owner) == 3
            for event in (
                "DELIVERY_PICKED_UP",
                "DELIVERY_IN_TRANSIT",
                "DELIVERY_DELIVERED",
                "DELIVERY_CONFIRMED",
            )
        ),
        "Donor receives progress and receipt notices for all three deliveries",
    )
    check(
        count("DONATION_COMPLETED", owner) == 1,
        "Parent completion produces one donor notice",
    )
    check(
        count("DELIVERY_CONFIRMED", stranger) == 0,
        "Unrelated donor receives no delivery notice",
    )


def verify_expiry_and_rejection(connection, fixture):
    owner, donation_id = fixture["donor_user"], fixture["donation_id"]
    with scenario(connection):
        rejected_before = count("DONATION_REJECTED", owner)
        donation = db.session.get(Donation, donation_id)
        transition_with_notification(donation, "REJECTED")
        db.session.commit()
        check(
            count("DONATION_REJECTED", owner) == rejected_before + 1,
            "Persisted donation rejection notifies its donor",
        )
    with scenario(connection):
        allocations_expired_before = count("ALLOCATION_EXPIRED", owner)
        donations_expired_before = count("DONATION_EXPIRED", owner)
        allocate_donation(actor(owner), donation_id)
        row = db.session.scalar(
            select(Allocation).where(Allocation.donation_id == donation_id)
        )
        ngo = next(
            fixture["ngo_users"][key]
            for key, value in fixture["ngos"].items()
            if value == row.ngo_id
        )
        respond_to_allocation(actor(ngo), row.id, accept=False)
        check(
            count("ALLOCATION_REJECTED", owner) == 1, "NGO rejection notifies the donor"
        )
        donation = db.session.get(Donation, donation_id)
        donation.pickup_deadline = datetime.now(UTC) - timedelta(seconds=1)
        db.session.commit()
        delivery.expire_pending_allocations(actor(owner), donation_id)
        delivery.expire_pending_allocations(actor(owner), donation_id)
        check(
            count("ALLOCATION_EXPIRED", owner) == allocations_expired_before + 2
            and count("DONATION_EXPIRED", owner) == donations_expired_before + 1,
            "Expired pending allocations and parent expire once per event",
        )
    with scenario(connection):
        people = volunteers()
        allocation, ngo = accepted(fixture)[0]
        task = delivery_id(
            delivery.assign_volunteer(actor(owner), allocation, people[0][0])
        )
        donation = db.session.get(Donation, donation_id)
        donation.pickup_deadline = datetime.now(UTC) - timedelta(seconds=1)
        db.session.commit()
        expect_error(
            lambda: delivery.update_delivery(actor(people[0][1]), task, "pickup"),
            ConflictError,
            "Expired pickup is rejected",
        )
        check(
            count("DELIVERY_EXPIRED", ngo) == 0,
            "Rejected pickup is not a persisted expiry report",
        )
        delivery.update_delivery(actor(people[0][1]), task, "fail")
        check(
            count("DELIVERY_EXPIRED", ngo) == count("DELIVERY_FAILED", ngo) == 1,
            "Recorded delivery failure and expiry notify the assigned NGO",
        )


def verify_races(app):
    with disposable_fixture_lifecycle():
        fixture = setup_fixtures()
        owner, donation = fixture["donor_user"], fixture["donation_id"]
        results = race(app, [lambda: allocate_donation(actor(owner), donation)] * 2)
        check(
            results.count("CONFLICT") == 1 and count("ALLOCATION_CREATED") == 3,
            "Concurrent allocation emits exactly one notice per allocated NGO",
        )
        ngo_by_profile = {
            profile: fixture["ngo_users"][name]
            for name, profile in fixture["ngos"].items()
        }
        rows = db.session.scalars(
            select(Allocation).where(Allocation.donation_id == donation)
        ).all()
        pairs = [(row.id, ngo_by_profile[row.ngo_id]) for row in rows]
        for identity, ngo in pairs:
            respond_to_allocation(actor(ngo), identity, accept=True)
        identity, ngo = pairs[0]
        volunteer, account = volunteers(isolate_ranking=False)[0]
        task = delivery_id(delivery.assign_volunteer(actor(owner), identity, volunteer))
        progress(task, account)
        db.session.rollback()
        results = race(
            app, [lambda: delivery.update_delivery(actor(ngo), task, "confirm")] * 2
        )
        check(
            results.count("CONFLICT") == 1 and count("DELIVERY_CONFIRMED", ngo) == 1,
            "Concurrent receipt emits exactly one notice to the assigned NGO",
        )


def main():
    app = create_app(config_overrides={"LOG_LEVEL": "WARNING"})
    with app.app_context():
        with rollback_database() as connection:
            fixture = setup_fixtures()
            check(
                count("DONATION_PRIORITIZED", fixture["donor_user"]) >= 1,
                "Actual urgency prioritization notifies the donor",
            )
            verify_inbox(app.test_client(), fixture)
            verify_expiry_and_rejection(connection, fixture)
            verify_lifecycle(fixture)
        verify_races(app)
    print(
        f"Notification checks: {verification.passed} passed, {verification.failed} failed"
    )
    return int(bool(verification.failed))


if __name__ == "__main__":
    raise SystemExit(main())
