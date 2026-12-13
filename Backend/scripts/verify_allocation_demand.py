"""Verify the complete NGO allocation demand pipeline."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import delete, func, select

from app import create_app
from app.core.exceptions import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ValidationError,
)
from app.extensions import db
from app.models import (
    Allocation,
    AllocationItem,
    AllocationStatus,
    DemandPrediction,
    Donation,
    DonationItem,
    DonationStatus,
    DonorProfile,
    NGOInventory,
    NGOProfile,
    User,
)
from app.modules.allocation.demand import (
    BENEFICIARY_FALLBACK,
    ML_PREDICTION,
    calculate_effective_demand,
    resolve_effective_demand,
)
from app.modules.predictions.demand import MODEL_VERSION
from app.modules.predictions.demand_history import (
    get_local_date,
)

MODELS = (
    User,
    NGOProfile,
    DonorProfile,
    Donation,
    DonationItem,
    Allocation,
    AllocationItem,
    NGOInventory,
    DemandPrediction,
)

passed = 0
failed = 0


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


def section(title):
    print(f"\n{title}")
    print("=" * 65)


def table_counts():
    return {
        model.__tablename__: db.session.scalar(select(func.count()).select_from(model))
        for model in MODELS
    }


def profile_snapshot(ngo):
    return {
        "current_beneficiaries": ngo.current_beneficiaries,
        "daily_capacity_meals": ngo.daily_capacity_meals,
        "is_verified": ngo.is_verified,
        "is_active": ngo.is_active,
        "address_id": ngo.address_id,
        "user_active": db.session.get(User, ngo.user_id).is_active,
    }


def verify():
    ngo = db.session.scalar(
        select(NGOProfile).where(NGOProfile.organization_name == "Demo NGO")
    )

    donor = db.session.scalar(
        select(DonorProfile).where(DonorProfile.organization_name == "Demo Restaurant")
    )

    if ngo is None or donor is None:
        raise RuntimeError("Demo NGO and Demo Restaurant are required.")

    ngo_id = ngo.id
    donor_id = donor.id

    now = datetime.now(UTC)
    today = get_local_date()

    original_counts = table_counts()
    original_profile = profile_snapshot(ngo)

    temporary_records = []

    def track(record):
        db.session.add(record)
        db.session.flush()

        temporary_records.append((type(record), record.id))

        return record

    def create_inventory(meals, expires_at):
        return track(
            NGOInventory(
                ngo_id=ngo_id,
                food_category="vegetarian",
                available_meals=meals,
                quantity_kg=(Decimal(meals) * Decimal("0.25")),
                expires_at=expires_at,
            )
        )

    def create_prediction(
        meals,
        forecast_date,
        predicted_at,
    ):
        return track(
            DemandPrediction(
                ngo_id=ngo_id,
                forecast_date=forecast_date,
                predicted_meal_demand=meals,
                input_features={},
                model_version=MODEL_VERSION,
                predicted_at=predicted_at,
            )
        )

    def create_allocation(meals, status):
        quantity = Decimal(meals) * Decimal("0.25")

        donation = track(
            Donation(
                donor_id=donor_id,
                pickup_address_id=donor.address_id,
                status=DonationStatus.CREATED.value,
                pickup_deadline=(now + timedelta(hours=2)),
                notes="Temporary demand integration test",
            )
        )

        item = track(
            DonationItem(
                donation_id=donation.id,
                food_type="cooked_meal",
                food_category="vegetarian",
                quantity_kg=quantity,
                meal_count=meals,
                prepared_at=(now - timedelta(hours=1)),
                usable_until=(now + timedelta(hours=5)),
                storage_condition="refrigerated",
                packaging_type="sealed",
            )
        )

        accepted_at = (
            now
            if status
            in (
                AllocationStatus.ACCEPTED.value,
                AllocationStatus.IN_DELIVERY.value,
                AllocationStatus.COMPLETED.value,
            )
            else None
        )

        allocation = track(
            Allocation(
                donation_id=donation.id,
                ngo_id=ngo_id,
                status=status,
                distance_km=4.141,
                matching_score=0.85,
                accepted_at=accepted_at,
            )
        )

        track(
            AllocationItem(
                allocation_id=allocation.id,
                donation_item_id=item.id,
                allocated_meals=meals,
                allocated_quantity_kg=quantity,
            )
        )

        return allocation

    def verify_state(
        label,
        *,
        demand,
        capacity,
        inventory,
        reserved,
        effective,
        source,
    ):
        result = resolve_effective_demand(ngo_id)

        expected = {
            "gross_demand_meals": demand,
            "daily_capacity_meals": capacity,
            "available_inventory_meals": inventory,
            "incoming_reserved_meals": reserved,
            "total_covered_meals": inventory + reserved,
            "unmet_demand_after_reservations": max(0, demand - inventory - reserved),
            "remaining_capacity_meals": max(0, capacity - inventory - reserved),
            "effective_demand_meals": effective,
            "can_receive_food": effective > 0,
            "demand_source": source,
        }

        for field, value in expected.items():
            check(
                result[field] == value,
                f"{label}: {field} = {value}",
            )

        return result

    try:
        # Isolate existing data within an uncommitted
        # local development database transaction.

        existing_allocations = db.session.scalars(
            select(Allocation).where(Allocation.ngo_id == ngo_id)
        ).all()

        for allocation in existing_allocations:
            db.session.delete(allocation)

        db.session.execute(delete(NGOInventory).where(NGOInventory.ngo_id == ngo_id))

        db.session.execute(
            delete(DemandPrediction).where(DemandPrediction.ngo_id == ngo_id)
        )

        ngo.current_beneficiaries = 300
        ngo.daily_capacity_meals = 500

        db.session.flush()

        section("1. BASELINE FALLBACK DEMAND")

        verify_state(
            "Baseline",
            demand=300,
            capacity=500,
            inventory=0,
            reserved=0,
            effective=300,
            source=BENEFICIARY_FALLBACK,
        )

        section("2. FORECAST DATE AND SELECTION")

        create_prediction(
            700.0,
            today - timedelta(days=1),
            now - timedelta(days=1),
        )

        create_prediction(
            800.0,
            today + timedelta(days=1),
            now - timedelta(minutes=10),
        )

        check(
            resolve_effective_demand(ngo_id)["demand_source"] == BENEFICIARY_FALLBACK,
            "Non-current forecasts ignored",
        )

        create_prediction(
            280.0,
            today,
            now - timedelta(minutes=5),
        )

        latest = create_prediction(
            349.25,
            today,
            now - timedelta(minutes=4),
        )

        result = verify_state(
            "ML forecast",
            demand=350,
            capacity=500,
            inventory=0,
            reserved=0,
            effective=350,
            source=ML_PREDICTION,
        )

        check(
            result["prediction_id"] == str(latest.id),
            "Latest prediction selected",
        )

        check(
            result["predicted_meal_demand"] == 349.25,
            "Original forecast value preserved",
        )

        section("3. INVENTORY INTEGRATION")

        stock = create_inventory(
            120,
            now + timedelta(hours=5),
        )

        create_inventory(
            100,
            now - timedelta(hours=1),
        )

        create_inventory(
            0,
            now + timedelta(hours=5),
        )

        result = verify_state(
            "Inventory",
            demand=350,
            capacity=500,
            inventory=120,
            reserved=0,
            effective=230,
            source=ML_PREDICTION,
        )

        check(
            result["available_inventory_batches"] == 1,
            "Expired and consumed batches excluded",
        )

        check(
            result["available_inventory_quantity_kg"] == "30.00",
            "Available inventory quantity preserved",
        )

        section("4. RESERVATION INTEGRATION")

        pending = create_allocation(
            30,
            AllocationStatus.PENDING.value,
        )

        accepted = create_allocation(
            20,
            AllocationStatus.ACCEPTED.value,
        )

        in_delivery = create_allocation(
            10,
            AllocationStatus.IN_DELIVERY.value,
        )

        for status in (
            AllocationStatus.COMPLETED.value,
            AllocationStatus.REJECTED.value,
            AllocationStatus.CANCELLED.value,
            AllocationStatus.EXPIRED.value,
            AllocationStatus.FAILED.value,
        ):
            create_allocation(50, status)

        result = verify_state(
            "Reservations",
            demand=350,
            capacity=500,
            inventory=120,
            reserved=60,
            effective=170,
            source=ML_PREDICTION,
        )

        check(
            result["incoming_allocation_count"] == 3,
            "Only three active allocations counted",
        )

        check(
            result["incoming_reserved_quantity_kg"] == "15.00",
            "Reserved quantity equals 15 kg",
        )

        section("5. CAPACITY RESTRICTIONS")

        ngo.daily_capacity_meals = 300
        db.session.flush()

        result = verify_state(
            "Capacity constrained",
            demand=350,
            capacity=300,
            inventory=120,
            reserved=60,
            effective=120,
            source=ML_PREDICTION,
        )

        check(
            result["capacity_constrained_unmet_meals"] == 50,
            "Capacity blocks 50 unmet meals",
        )

        check(
            result["capacity_utilization"] == 0.6,
            "Current capacity utilization equals 60%",
        )

        ngo.daily_capacity_meals = 150
        db.session.flush()

        result = verify_state(
            "Capacity exceeded",
            demand=350,
            capacity=150,
            inventory=120,
            reserved=60,
            effective=0,
            source=ML_PREDICTION,
        )

        check(
            result["capacity_excess_meals"] == 30,
            "Capacity exceeded by 30 meals",
        )

        check(
            result["capacity_utilization"] == 1.2,
            "Over-capacity utilization preserved",
        )

        ngo.daily_capacity_meals = 300
        db.session.flush()

        section("6. INVENTORY CONSUMPTION")

        stock.available_meals = 80
        stock.quantity_kg = Decimal("20.00")

        db.session.flush()

        verify_state(
            "After consumption",
            demand=350,
            capacity=300,
            inventory=80,
            reserved=60,
            effective=160,
            source=ML_PREDICTION,
        )

        section("7. RESERVATION RELEASE")

        pending.status = AllocationStatus.REJECTED.value
        db.session.flush()

        verify_state(
            "After rejection",
            demand=350,
            capacity=300,
            inventory=80,
            reserved=30,
            effective=190,
            source=ML_PREDICTION,
        )

        accepted.status = AllocationStatus.CANCELLED.value
        db.session.flush()

        verify_state(
            "After cancellation",
            demand=350,
            capacity=300,
            inventory=80,
            reserved=10,
            effective=210,
            source=ML_PREDICTION,
        )

        section("8. SIMULATED DELIVERY HANDOVER")

        before = resolve_effective_demand(ngo_id)

        # Simulate a completed delivery by moving
        # reserved meals into available inventory.
        # The real delivery service comes in Stage 8.

        in_delivery.status = AllocationStatus.COMPLETED.value

        create_inventory(
            10,
            now + timedelta(hours=5),
        )

        db.session.flush()

        after = verify_state(
            "After delivery",
            demand=350,
            capacity=300,
            inventory=90,
            reserved=0,
            effective=210,
            source=ML_PREDICTION,
        )

        check(
            before["total_covered_meals"] == after["total_covered_meals"],
            "Delivery handover preserves covered meals",
        )

        check(
            before["effective_demand_meals"] == after["effective_demand_meals"],
            "Delivery handover does not double-count meals",
        )

        section("9. ZERO ML FORECAST")

        create_prediction(
            0.0,
            today,
            now - timedelta(minutes=1),
        )

        verify_state(
            "Zero forecast",
            demand=0,
            capacity=300,
            inventory=90,
            reserved=0,
            effective=0,
            source=ML_PREDICTION,
        )

        section("10. OPERATIONAL VALIDATION")

        expect_error(
            lambda: resolve_effective_demand(uuid4()),
            NotFoundError,
            "Unknown NGO rejected",
        )

        ngo.is_verified = False
        db.session.flush()

        expect_error(
            lambda: resolve_effective_demand(ngo_id),
            ForbiddenError,
            "Unverified NGO rejected",
        )

        ngo.is_verified = True
        ngo.is_active = False
        db.session.flush()

        expect_error(
            lambda: resolve_effective_demand(ngo_id),
            ForbiddenError,
            "Inactive NGO rejected",
        )

        ngo.is_active = True
        ngo.daily_capacity_meals = 0
        db.session.flush()

        expect_error(
            lambda: resolve_effective_demand(ngo_id),
            ConflictError,
            "Zero capacity NGO rejected",
        )

        ngo.daily_capacity_meals = 300

        user = db.session.get(User, ngo.user_id)
        user.is_active = False
        db.session.flush()

        expect_error(
            lambda: resolve_effective_demand(ngo_id),
            ForbiddenError,
            "Inactive NGO user rejected",
        )

        user.is_active = True
        ngo.address_id = None
        db.session.flush()

        expect_error(
            lambda: resolve_effective_demand(ngo_id),
            ConflictError,
            "NGO without address rejected",
        )

        ngo.address_id = original_profile["address_id"]
        db.session.flush()

        section("11. CALCULATION INVARIANTS")

        combinations = 0
        valid = True

        for d in (0, 100, 300, 500):
            for c in (0, 100, 300, 500):
                for i in (0, 50, 150, 600):
                    for a in (0, 25, 100, 600):
                        result = calculate_effective_demand(d, c, i, a)

                        effective = result["effective_demand_meals"]

                        valid = valid and (effective == max(0, min(d, c) - i - a))

                        combinations += 1

        check(
            valid,
            f"Formula verified across {combinations} combinations",
        )

        expect_error(
            lambda: calculate_effective_demand(-1, 300, 100, 20),
            ValidationError,
            "Negative demand rejected",
        )

        expect_error(
            lambda: calculate_effective_demand(300, True, 100, 20),
            ValidationError,
            "Boolean capacity rejected",
        )

        section("12. READ-ONLY SERVICE")

        before_counts = table_counts()

        first = resolve_effective_demand(ngo_id)
        second = resolve_effective_demand(ngo_id)

        # Inventory timestamps naturally differ.
        first.pop("inventory_as_of")
        second.pop("inventory_as_of")

        check(
            first == second,
            "Repeated demand calculations consistent",
        )

        check(
            table_counts() == before_counts,
            "Demand service creates no records",
        )

    finally:
        db.session.rollback()
        db.session.expire_all()

    section("13. DATABASE PRESERVATION")

    check(
        table_counts() == original_counts,
        "Original table counts preserved",
    )

    check(
        all(
            db.session.get(model, record_id) is None
            for model, record_id in temporary_records
        ),
        "All temporary records removed",
    )

    restored_ngo = db.session.get(NGOProfile, ngo_id)

    check(
        profile_snapshot(restored_ngo) == original_profile,
        "Original NGO and user information preserved",
    )

    db.session.rollback()


def main():
    app = create_app()

    with app.app_context():
        verify()

    section("FINAL ALLOCATION DEMAND VERIFICATION")

    print(f"Passed: {passed}")
    print(f"Failed: {failed}")
    print(f"Total:  {passed + failed}")

    if failed == 0:
        print("STATUS: ALLOCATION_DEMAND_VERIFIED")

    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
