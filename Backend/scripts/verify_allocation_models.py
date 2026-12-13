"""Functional verification of inventory and allocation models."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import func, inspect, select
from sqlalchemy.exc import IntegrityError

from app import create_app
from app.extensions import db
from app.models import (
    Allocation,
    AllocationItem,
    AllocationStatus,
    Donation,
    DonationItem,
    DonationStatus,
    DonorProfile,
    NGOInventory,
    NGOProfile,
)

PASSED = 0
FAILED = 0


def section(title):
    print("\n" + "=" * 65)
    print(title)
    print("=" * 65)


def check(condition, message):
    global PASSED, FAILED

    if condition:
        PASSED += 1
        print(f"[PASS] {message}")
    else:
        FAILED += 1
        print(f"[FAIL] {message}")


def expect_integrity_error(factory, message):
    """Verify database rejection using an isolated savepoint."""

    try:
        with db.session.begin_nested():
            db.session.add(factory())
            db.session.flush()
    except IntegrityError:
        check(True, message)
    else:
        check(False, message)


def count_records(model):
    return db.session.scalar(select(func.count()).select_from(model))


def verify_schema():
    section("1. DATABASE SCHEMA")

    inspector = inspect(db.engine)

    expected = {
        "ngo_inventory": {
            "columns": 8,
            "foreign_keys": 1,
            "checks": 4,
            "unique": 0,
        },
        "allocations": {
            "columns": 9,
            "foreign_keys": 2,
            "checks": 4,
            "unique": 0,
        },
        "allocation_items": {
            "columns": 7,
            "foreign_keys": 2,
            "checks": 2,
            "unique": 1,
        },
    }

    for table, counts in expected.items():
        check(
            inspector.has_table(table),
            f"{table} exists",
        )

        check(
            len(inspector.get_columns(table)) == counts["columns"],
            f"{table}: correct column count",
        )

        check(
            inspector.get_pk_constraint(table)["constrained_columns"] == ["id"],
            f"{table}: UUID identifier primary key",
        )

        check(
            len(inspector.get_foreign_keys(table)) == counts["foreign_keys"],
            f"{table}: correct foreign key count",
        )

        check(
            len(inspector.get_check_constraints(table)) == counts["checks"],
            f"{table}: correct check constraint count",
        )

        check(
            len(inspector.get_unique_constraints(table)) == counts["unique"],
            f"{table}: correct unique constraint count",
        )

    expected_indexes = {
        "ngo_inventory": {
            "ix_ngo_inventory_ngo_expires_at",
            "ix_ngo_inventory_ngo_food_category",
        },
        "allocations": {
            "ix_allocations_donation_status",
            "ix_allocations_ngo_status",
        },
        "allocation_items": {
            "ix_allocation_items_donation_item_id",
        },
    }

    for table, names in expected_indexes.items():
        actual = {index["name"] for index in inspector.get_indexes(table)}

        check(
            names.issubset(actual),
            f"{table}: expected indexes exist",
        )


def get_source_profiles():
    donor = db.session.scalar(
        select(DonorProfile)
        .where(
            DonorProfile.is_verified.is_(True),
            DonorProfile.address_id.is_not(None),
        )
        .limit(1)
    )

    ngo = db.session.scalar(
        select(NGOProfile)
        .where(
            NGOProfile.is_verified.is_(True),
            NGOProfile.is_active.is_(True),
        )
        .limit(1)
    )

    if donor is None or ngo is None:
        raise RuntimeError(
            "A verified donor with an address and an active verified NGO are required."
        )

    return donor, ngo


def create_test_donation(donor, now):
    donation = Donation(
        donor_id=donor.id,
        pickup_address_id=donor.address_id,
        status=DonationStatus.PRIORITIZED.value,
        pickup_deadline=now + timedelta(hours=2),
        notes="Temporary allocation verification donation",
    )

    item = DonationItem(
        food_type="rice_based",
        food_category="vegetarian",
        quantity_kg=Decimal("25.00"),
        meal_count=100,
        prepared_at=now - timedelta(hours=1),
        usable_until=now + timedelta(hours=5),
        storage_condition="insulated",
        packaging_type="covered_container",
    )

    donation.items.append(item)

    db.session.add(donation)
    db.session.flush()

    return donation, item


def verify_inventory(ngo, now):
    section("2. NGO INVENTORY")

    def make_inventory(**overrides):
        data = {
            "ngo_id": ngo.id,
            "food_category": "vegetarian",
            "available_meals": 100,
            "quantity_kg": Decimal("25.00"),
            "expires_at": now + timedelta(hours=5),
        }

        data.update(overrides)

        return NGOInventory(**data)

    inventory = make_inventory()

    db.session.add(inventory)
    db.session.flush()

    check(
        inventory.id is not None,
        "Inventory record created",
    )

    check(
        inventory.available_meals == 100,
        "Available meal count preserved",
    )

    check(
        inventory.quantity_kg == Decimal("25.00"),
        "Decimal food quantity preserved",
    )

    check(
        inventory.created_at is not None,
        "Inventory creation timestamp generated",
    )

    second_batch = make_inventory(
        available_meals=50,
        quantity_kg=Decimal("12.50"),
        expires_at=now + timedelta(hours=8),
    )

    db.session.add(second_batch)
    db.session.flush()

    check(
        inventory.id != second_batch.id,
        "Multiple batches of same category supported",
    )

    empty_batch = make_inventory(
        available_meals=0,
        quantity_kg=Decimal("0.00"),
    )

    db.session.add(empty_batch)
    db.session.flush()

    check(
        empty_batch.available_meals == 0,
        "Zero-stock batch supported",
    )

    invalid_cases = [
        (
            {"food_category": "invalid"},
            "Invalid food category rejected",
        ),
        (
            {"available_meals": -1},
            "Negative meal count rejected",
        ),
        (
            {"quantity_kg": Decimal("-1.00")},
            "Negative food quantity rejected",
        ),
        (
            {"available_meals": 0},
            "Zero meals with positive weight rejected",
        ),
        (
            {"quantity_kg": Decimal("0.00")},
            "Positive meals with zero weight rejected",
        ),
        (
            {"quantity_kg": Decimal("NaN")},
            "Non-finite inventory quantity rejected",
        ),
        (
            {"ngo_id": uuid4()},
            "Invalid NGO foreign key rejected",
        ),
        (
            {"expires_at": None},
            "Missing inventory expiry rejected",
        ),
    ]

    for overrides, message in invalid_cases:
        expect_integrity_error(
            lambda values=overrides: make_inventory(**values),
            message,
        )


def verify_allocations(donation, ngo, now):
    section("3. FOOD ALLOCATIONS")

    def make_allocation(**overrides):
        data = {
            "donation_id": donation.id,
            "ngo_id": ngo.id,
            "distance_km": 3.5,
            "matching_score": 0.85,
        }

        data.update(overrides)

        return Allocation(**data)

    allocation = make_allocation()

    db.session.add(allocation)
    db.session.flush()

    check(
        allocation.id is not None,
        "Allocation created successfully",
    )

    check(
        allocation.status == AllocationStatus.PENDING.value,
        "Default allocation status is PENDING",
    )

    check(
        allocation.accepted_at is None,
        "Pending allocation has no acceptance timestamp",
    )

    check(
        allocation.distance_km == 3.5,
        "Geographical distance preserved",
    )

    check(
        allocation.matching_score == 0.85,
        "Matching score preserved",
    )

    accepted = make_allocation(
        status=AllocationStatus.ACCEPTED.value,
        accepted_at=now,
    )

    db.session.add(accepted)
    db.session.flush()

    check(
        accepted.accepted_at is not None,
        "Accepted allocation supports acceptance timestamp",
    )

    invalid_cases = [
        (
            {"status": "UNKNOWN"},
            "Invalid allocation status rejected",
        ),
        (
            {"distance_km": -1.0},
            "Negative distance rejected",
        ),
        (
            {"distance_km": 20101.0},
            "Out-of-range distance rejected",
        ),
        (
            {"distance_km": float("inf")},
            "Infinite distance rejected",
        ),
        (
            {"distance_km": float("nan")},
            "NaN distance rejected",
        ),
        (
            {"matching_score": -0.1},
            "Negative matching score rejected",
        ),
        (
            {"matching_score": 1.1},
            "Matching score above one rejected",
        ),
        (
            {"matching_score": float("nan")},
            "NaN matching score rejected",
        ),
        (
            {"matching_score": float("inf")},
            "Infinite matching score rejected",
        ),
        (
            {"status": "ACCEPTED"},
            "Accepted status without timestamp rejected",
        ),
        (
            {"status": "IN_DELIVERY"},
            "Delivery status without timestamp rejected",
        ),
        (
            {"status": "COMPLETED"},
            "Completed status without timestamp rejected",
        ),
        (
            {"accepted_at": now},
            "Pending status with acceptance timestamp rejected",
        ),
        (
            {
                "status": "REJECTED",
                "accepted_at": now,
            },
            "Rejected status with acceptance timestamp rejected",
        ),
        (
            {"donation_id": uuid4()},
            "Invalid donation foreign key rejected",
        ),
        (
            {"ngo_id": uuid4()},
            "Invalid NGO foreign key rejected",
        ),
    ]

    for overrides, message in invalid_cases:
        expect_integrity_error(
            lambda values=overrides: make_allocation(**values),
            message,
        )

    return allocation, accepted


def verify_allocation_items(allocation, accepted, item):
    section("4. ALLOCATION ITEMS")

    def make_item(**overrides):
        data = {
            "allocation_id": allocation.id,
            "donation_item_id": item.id,
            "allocated_meals": 60,
            "allocated_quantity_kg": Decimal("15.00"),
        }

        data.update(overrides)

        return AllocationItem(**data)

    allocated_item = make_item()

    db.session.add(allocated_item)
    db.session.flush()

    check(
        allocated_item.id is not None,
        "Allocation item created successfully",
    )

    check(
        allocated_item.allocated_meals == 60,
        "Allocated meal count preserved",
    )

    check(
        allocated_item.allocated_quantity_kg == Decimal("15.00"),
        "Allocated weight preserved",
    )

    check(
        allocated_item.allocation.id == allocation.id,
        "Allocation item parent relationship works",
    )

    check(
        allocated_item in allocation.items,
        "Allocation child relationship works",
    )

    second_item = make_item(
        allocation_id=accepted.id,
        allocated_meals=40,
        allocated_quantity_kg=Decimal("10.00"),
    )

    db.session.add(second_item)
    db.session.flush()

    check(
        second_item.id != allocated_item.id,
        "Donation item supports multiple allocations",
    )

    check(
        allocated_item.allocated_meals + second_item.allocated_meals == item.meal_count,
        "Sample allocated meals equal original meals",
    )

    check(
        allocated_item.allocated_quantity_kg + second_item.allocated_quantity_kg
        == item.quantity_kg,
        "Sample allocated weight equals original weight",
    )

    expect_integrity_error(
        make_item,
        "Duplicate item within same allocation rejected",
    )

    # Use a fresh allocation to isolate quantity constraints.
    fresh = Allocation(
        donation_id=allocation.donation_id,
        ngo_id=allocation.ngo_id,
        distance_km=2.0,
        matching_score=0.75,
    )

    db.session.add(fresh)
    db.session.flush()

    invalid_cases = [
        (
            {"allocated_meals": 0},
            "Zero allocated meals rejected",
        ),
        (
            {"allocated_meals": -1},
            "Negative allocated meals rejected",
        ),
        (
            {"allocated_quantity_kg": Decimal("0.00")},
            "Zero allocated weight rejected",
        ),
        (
            {"allocated_quantity_kg": Decimal("-1.00")},
            "Negative allocated weight rejected",
        ),
        (
            {"allocated_quantity_kg": Decimal("NaN")},
            "Non-finite allocated weight rejected",
        ),
        (
            {"allocation_id": uuid4()},
            "Invalid allocation foreign key rejected",
        ),
        (
            {"donation_item_id": uuid4()},
            "Invalid donation item foreign key rejected",
        ),
    ]

    for overrides, message in invalid_cases:
        values = {
            "allocation_id": fresh.id,
            **overrides,
        }

        expect_integrity_error(
            lambda data=values: make_item(**data),
            message,
        )


def verify_cascade(allocation):
    section("5. ALLOCATION ITEM CASCADE")

    allocation_id = allocation.id

    # Direct SQLAlchemy Core deletion verifies the database
    # foreign key cascade rather than only the ORM cascade.
    db.session.execute(
        Allocation.__table__.delete().where(Allocation.__table__.c.id == allocation_id)
    )

    remaining = db.session.scalar(
        select(func.count())
        .select_from(AllocationItem)
        .where(AllocationItem.allocation_id == allocation_id)
    )

    check(
        remaining == 0,
        "Deleting allocation cascades to allocation items",
    )


def main():
    app = create_app()

    with app.app_context():
        tracked_models = [
            DonorProfile,
            NGOProfile,
            Donation,
            DonationItem,
            NGOInventory,
            Allocation,
            AllocationItem,
        ]

        original_counts = {model: count_records(model) for model in tracked_models}

        try:
            verify_schema()

            donor, ngo = get_source_profiles()

            now = datetime.now(UTC)

            donation, item = create_test_donation(
                donor,
                now,
            )

            verify_inventory(ngo, now)

            allocation, accepted = verify_allocations(
                donation,
                ngo,
                now,
            )

            verify_allocation_items(
                allocation,
                accepted,
                item,
            )

            verify_cascade(allocation)

        except Exception as exc:
            check(
                False,
                f"Unexpected verification error: {exc}",
            )
            raise

        finally:
            # No verification records are committed.
            db.session.rollback()
            db.session.remove()

            section("6. DATABASE PRESERVATION")

            for model, original in original_counts.items():
                check(
                    count_records(model) == original,
                    f"{model.__tablename__}: original count preserved",
                )

            db.session.remove()

            section("FINAL VERIFICATION SUMMARY")

            print(f"Passed: {PASSED}")
            print(f"Failed: {FAILED}")
            print(f"Total:  {PASSED + FAILED}")

            if FAILED == 0:
                print("\nALL INVENTORY AND ALLOCATION MODEL CHECKS PASSED")

    return 1 if FAILED else 0


if __name__ == "__main__":
    raise SystemExit(main())
