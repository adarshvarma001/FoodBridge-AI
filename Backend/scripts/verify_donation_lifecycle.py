"""Functional verification of donation lifecycle rules."""

from datetime import UTC, datetime, timedelta
from itertools import product

from app.core.exceptions import ConflictError
from app.models import Donation, DonationItem, DonationStatus
from app.modules.donations.lifecycle import (
    can_transition,
    get_allowed_transitions,
    is_donation_expired,
    is_terminal_status,
    transition_donation,
)

passed = 0
failed = 0

EXPECTED_TRANSITIONS = {
    "CREATED": {
        "PRIORITIZED", "CANCELLED", "EXPIRED", "REJECTED"
    },
    "PRIORITIZED": {
        "MATCHED", "CANCELLED", "EXPIRED", "REJECTED"
    },
    "MATCHED": {
        "ALLOCATED", "CANCELLED", "EXPIRED"
    },
    "ALLOCATED": {
        "ACCEPTED", "EXPIRED", "FAILED"
    },
    "ACCEPTED": {
        "VOLUNTEER_ASSIGNED", "EXPIRED", "FAILED"
    },
    "VOLUNTEER_ASSIGNED": {
        "PICKED_UP", "EXPIRED", "FAILED"
    },
    "PICKED_UP": {
        "IN_TRANSIT", "FAILED"
    },
    "IN_TRANSIT": {
        "DELIVERED", "FAILED"
    },
    "DELIVERED": {
        "COMPLETED"
    },
    "COMPLETED": set(),
    "CANCELLED": set(),
    "EXPIRED": set(),
    "REJECTED": set(),
    "FAILED": set(),
}

EXPECTED_TERMINAL = {
    "COMPLETED",
    "CANCELLED",
    "EXPIRED",
    "REJECTED",
    "FAILED",
}

NORMAL_WORKFLOW = [
    "CREATED",
    "PRIORITIZED",
    "MATCHED",
    "ALLOCATED",
    "ACCEPTED",
    "VOLUNTEER_ASSIGNED",
    "PICKED_UP",
    "IN_TRANSIT",
    "DELIVERED",
    "COMPLETED",
]

PRE_PICKUP = NORMAL_WORKFLOW[:6]


def check(name, condition):
    global passed, failed

    if condition:
        passed += 1
        print(f"[PASS] {name}")
    else:
        failed += 1
        print(f"[FAIL] {name}")


def build_donation(
    status="CREATED",
    expired_deadline=False,
    expired_food=False,
):
    now = datetime.now(UTC)

    deadline = (
        now - timedelta(hours=1)
        if expired_deadline
        else now + timedelta(hours=2)
    )

    usable_until = (
        now - timedelta(minutes=30)
        if expired_food
        else now + timedelta(hours=5)
    )

    donation = Donation(
        status=status,
        pickup_deadline=deadline,
        notes="Lifecycle verification",
    )

    donation.items.append(
        DonationItem(
            food_type="rice_based",
            food_category="vegetarian",
            quantity_kg=20,
            meal_count=75,
            prepared_at=now - timedelta(hours=2),
            usable_until=usable_until,
            storage_condition="insulated",
            packaging_type="covered_container",
        )
    )

    return donation


def transition_rejected(donation, target):
    original_status = donation.status

    try:
        transition_donation(donation, target)
    except ConflictError:
        return donation.status == original_status

    return False


def main():

    # 1. Status definitions

    print("\n1. STATUS DEFINITIONS")

    actual_statuses = {
        status.value
        for status in DonationStatus
    }

    check(
        "All 14 statuses defined",
        len(actual_statuses) == 14,
    )

    check(
        "All statuses covered by lifecycle rules",
        actual_statuses == set(EXPECTED_TRANSITIONS),
    )

    # 2. Allowed transitions

    print("\n2. ALLOWED TRANSITIONS")

    for status, expected in EXPECTED_TRANSITIONS.items():

        actual = set(
            get_allowed_transitions(status)
        )

        check(
            f"{status} transition rules correct",
            actual == expected,
        )

    # 3. Complete transition matrix

    print("\n3. COMPLETE TRANSITION MATRIX")

    for current, target in product(
        EXPECTED_TRANSITIONS,
        repeat=2,
    ):

        expected = (
            target in EXPECTED_TRANSITIONS[current]
        )

        actual = can_transition(current, target)

        check(
            f"{current} -> {target}: "
            f"{'ALLOWED' if expected else 'BLOCKED'}",
            actual == expected,
        )

    # 4. Terminal states

    print("\n4. TERMINAL STATE PROTECTION")

    for status in EXPECTED_TRANSITIONS:

        check(
            f"{status} terminal classification correct",
            is_terminal_status(status)
            == (status in EXPECTED_TERMINAL),
        )

    for status in sorted(EXPECTED_TERMINAL):

        donation = build_donation(status)

        check(
            f"{status} cannot return to CREATED",
            transition_rejected(donation, "CREATED"),
        )

    # 5. Complete normal lifecycle

    print("\n5. COMPLETE NORMAL LIFECYCLE")

    donation = build_donation()

    for target in NORMAL_WORKFLOW[1:]:

        previous = donation.status

        changed = transition_donation(
            donation,
            target,
        )

        check(
            f"{previous} -> {target} successful",
            changed is True
            and donation.status == target,
        )

    check(
        "Donation lifecycle completed",
        donation.status == "COMPLETED",
    )

    # 6. Invalid transitions

    print("\n6. INVALID TRANSITIONS")

    invalid_transitions = [
        ("CREATED", "COMPLETED"),
        ("CREATED", "ALLOCATED"),
        ("PRIORITIZED", "DELIVERED"),
        ("MATCHED", "PICKED_UP"),
        ("ALLOCATED", "CREATED"),
        ("ACCEPTED", "CANCELLED"),
        ("PICKED_UP", "CANCELLED"),
        ("IN_TRANSIT", "CREATED"),
        ("DELIVERED", "MATCHED"),
    ]

    for current, target in invalid_transitions:

        donation = build_donation(current)

        check(
            f"{current} -> {target} rejected",
            transition_rejected(donation, target),
        )

    # 7. Repeated transitions

    print("\n7. REPEATED TRANSITIONS")

    for status in EXPECTED_TRANSITIONS:

        donation = build_donation(status)

        changed = transition_donation(
            donation,
            status,
        )

        check(
            f"Repeated {status} transition is a no-op",
            changed is False
            and donation.status == status,
        )

    # 8. Expiry detection

    print("\n8. EXPIRY DETECTION")

    for status in PRE_PICKUP:

        donation = build_donation(status)

        check(
            f"Valid {status} donation not expired",
            not is_donation_expired(donation),
        )

        donation = build_donation(
            status,
            expired_deadline=True,
        )

        check(
            f"{status} passed deadline detected",
            is_donation_expired(donation),
        )

        donation = build_donation(
            status,
            expired_food=True,
        )

        check(
            f"{status} expired food detected",
            is_donation_expired(donation),
        )

    # 9. Post-pickup and terminal expiry restrictions

    print("\n9. POST-PICKUP AND TERMINAL EXPIRY")

    for status in EXPECTED_TRANSITIONS:

        if status in PRE_PICKUP:
            continue

        donation = build_donation(
            status,
            expired_deadline=True,
            expired_food=True,
        )

        check(
            f"{status} excluded from pre-pickup expiry",
            not is_donation_expired(donation),
        )

    # 10. Expiry transitions

    print("\n10. EXPIRY TRANSITIONS")

    for status in PRE_PICKUP:

        donation = build_donation(
            status,
            expired_deadline=True,
        )

        changed = transition_donation(
            donation,
            "EXPIRED",
        )

        check(
            f"Expired {status} transitions to EXPIRED",
            changed is True
            and donation.status == "EXPIRED",
        )

        donation = build_donation(status)

        check(
            f"Valid {status} cannot become EXPIRED",
            transition_rejected(
                donation,
                "EXPIRED",
            ),
        )

    # 11. Expired workflow protection

    print("\n11. EXPIRED WORKFLOW PROTECTION")

    for index, status in enumerate(PRE_PICKUP):

        donation = build_donation(
            status,
            expired_deadline=True,
        )

        target = NORMAL_WORKFLOW[index + 1]

        check(
            f"Expired {status} cannot reach {target}",
            transition_rejected(
                donation,
                target,
            ),
        )

    # 12. Alternative terminal transitions

    print("\n12. ALTERNATIVE TERMINAL TRANSITIONS")

    for status in (
        "CREATED",
        "PRIORITIZED",
        "MATCHED",
    ):

        donation = build_donation(status)

        check(
            f"{status} cancellation successful",
            transition_donation(
                donation,
                "CANCELLED",
            )
            and donation.status == "CANCELLED",
        )

    for status in (
        "CREATED",
        "PRIORITIZED",
    ):

        donation = build_donation(status)

        check(
            f"{status} rejection successful",
            transition_donation(
                donation,
                "REJECTED",
            )
            and donation.status == "REJECTED",
        )

    for status in (
        "ALLOCATED",
        "ACCEPTED",
        "VOLUNTEER_ASSIGNED",
        "PICKED_UP",
        "IN_TRANSIT",
    ):

        donation = build_donation(status)

        check(
            f"{status} failure transition successful",
            transition_donation(
                donation,
                "FAILED",
            )
            and donation.status == "FAILED",
        )

    # Final summary

    print("\n" + "=" * 50)
    print("DONATION LIFECYCLE VERIFICATION")
    print("=" * 50)

    print(f"Passed: {passed}")
    print(f"Failed: {failed}")
    print(f"Total:  {passed + failed}")

    if failed == 0 and passed == 318:
        print("STATUS: DONATION_LIFECYCLE_VERIFIED")
    else:
        print("STATUS: DONATION_LIFECYCLE_VERIFICATION_FAILED")
        raise SystemExit(1)


if __name__ == "__main__":
    main()