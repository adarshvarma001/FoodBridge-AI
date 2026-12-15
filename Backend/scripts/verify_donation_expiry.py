"""Verify expiry persistence in an otherwise empty development donation database."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import func, select

from app import create_app
from app.extensions import db
from app.models import Donation, DonationItem, DonorProfile
from app.modules.donations.services import expire_pending_donations
from scripts.verify_allocation import rollback_database


def main():
    app = create_app()
    passed = 0

    def check(name, condition):
        nonlocal passed
        if not condition:
            raise AssertionError(name)
        passed += 1
        print(f"[PASS] {name}")

    with app.app_context(), rollback_database():
        if db.session.scalar(select(func.count()).select_from(Donation)) != 0:
            raise SystemExit("Safety stop: use an empty development donation database.")
        donor = db.session.scalar(
            select(DonorProfile)
            .where(
                DonorProfile.is_verified.is_(True),
                DonorProfile.address_id.is_not(None),
            )
            .limit(1)
        )
        if donor is None:
            raise SystemExit("A verified donor with an address is required.")
        now = datetime.now(UTC)
        cases = [
            ("CREATED", True, False, "EXPIRED"),
            ("PRIORITIZED", False, True, "EXPIRED"),
            ("MATCHED", True, False, "EXPIRED"),
            ("CREATED", False, False, "CREATED"),
            ("PRIORITIZED", False, False, "PRIORITIZED"),
            ("MATCHED", False, False, "MATCHED"),
            ("ALLOCATED", True, True, "ALLOCATED"),
            ("ACCEPTED", True, True, "ACCEPTED"),
            ("VOLUNTEER_ASSIGNED", True, True, "VOLUNTEER_ASSIGNED"),
            ("PICKED_UP", True, True, "PICKED_UP"),
            ("IN_TRANSIT", True, True, "IN_TRANSIT"),
            ("DELIVERED", True, True, "DELIVERED"),
            ("COMPLETED", True, True, "COMPLETED"),
            ("CANCELLED", True, True, "CANCELLED"),
            ("EXPIRED", True, True, "EXPIRED"),
            ("REJECTED", True, True, "REJECTED"),
            ("FAILED", True, True, "FAILED"),
        ]
        ids = []
        try:
            for status, late, spoiled, expected in cases:
                record = Donation(
                    id=uuid4(),
                    donor_id=donor.id,
                    pickup_address_id=donor.address_id,
                    status=status,
                    pickup_deadline=now + timedelta(hours=-1 if late else 2),
                    notes="Temporary expiry verification",
                )
                record.items.append(
                    DonationItem(
                        food_type="rice_based",
                        food_category="vegetarian",
                        quantity_kg=Decimal("10.00"),
                        meal_count=40,
                        prepared_at=now - timedelta(hours=3),
                        usable_until=now + timedelta(hours=-0.5 if spoiled else 5),
                        storage_condition="insulated",
                        packaging_type="covered_container",
                    )
                )
                ids.append(record.id)
                db.session.add(record)
            db.session.commit()
            check(
                "17 temporary donations persisted",
                len(ids) == 17
                and all(db.session.get(Donation, i) is not None for i in ids),
            )
            result = expire_pending_donations()
            check("Six eligible donations checked", result["checked_count"] == 6)
            check("Exactly three donations expired", result["expired_count"] == 3)
            check(
                "Correct expired IDs returned",
                set(result["expired_donation_ids"]) == {str(i) for i in ids[:3]},
            )
            db.session.remove()
            for index, (record_id, case) in enumerate(zip(ids, cases), 1):
                record = db.session.get(Donation, record_id)
                check(
                    f"Case {index}: {case[0]} -> {case[3]} persisted",
                    record is not None and record.status == case[3],
                )
            check(
                "All food items preserved",
                all(len(db.session.get(Donation, i).items) == 1 for i in ids),
            )
            again = expire_pending_donations()
            check(
                "Repeated run expires no additional donations",
                again["expired_count"] == 0,
            )
            check(
                "Only three valid pending donations remain eligible",
                again["checked_count"] == 3,
            )
        finally:
            db.session.rollback()
            for record_id in ids:
                record = db.session.get(Donation, record_id)
                if record is not None:
                    db.session.delete(record)
            db.session.commit()
            check(
                "Temporary donations removed",
                all(db.session.get(Donation, i) is None for i in ids),
            )
        print(f"\nPassed: {passed}\nFailed: 0\nTotal: {passed}")
        print("STATUS: DONATION_EXPIRY_VERIFIED")


if __name__ == "__main__":
    main()
