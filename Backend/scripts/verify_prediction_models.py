"""Functional verification of ML prediction database models."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app import create_app
from app.extensions import db
from app.models import (
    DemandPrediction,
    Donation,
    DonationItem,
    DonorProfile,
    NGODailyDemand,
    NGOProfile,
    UrgencyPrediction,
)

app = create_app()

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


def expect_rejection(factory, message):
    try:
        with db.session.begin_nested():
            db.session.add(factory())
            db.session.flush()
    except IntegrityError:
        check(True, message)
    else:
        check(False, message)


def main():
    with app.app_context():
        try:
            now = datetime.now(UTC)

            donor = db.session.scalar(
                select(DonorProfile).where(
                    DonorProfile.is_verified.is_(True),
                    DonorProfile.address_id.is_not(None),
                )
            )

            ngo = db.session.scalar(
                select(NGOProfile).where(
                    NGOProfile.is_verified.is_(True),
                    NGOProfile.is_active.is_(True),
                )
            )

            if donor is None or ngo is None:
                raise RuntimeError(
                    "Verified donor and NGO records required."
                )

            print("\nTEMPORARY TEST DATA")
            print("=" * 50)

            donation = Donation(
                donor_id=donor.id,
                pickup_address_id=donor.address_id,
                status="CREATED",
                pickup_deadline=now + timedelta(hours=2),
                notes="Temporary ML database verification",
            )

            item = DonationItem(
                food_type="rice_based",
                food_category="vegetarian",
                quantity_kg=Decimal("15.00"),
                meal_count=50,
                prepared_at=now - timedelta(hours=2),
                usable_until=now + timedelta(hours=5),
                storage_condition="insulated",
                packaging_type="covered_container",
            )

            donation.items.append(item)

            db.session.add(donation)
            db.session.flush()

            item_id = item.id
            ngo_id = ngo.id

            check(donation.id is not None, "Donation created")
            check(item_id is not None, "Donation item created")

            urgency_data = {
                "donation_item_id": item_id,
                "urgency_level": "MEDIUM",
                "eligibility_status": "ELIGIBLE",
                "confidence": 0.657736,
                "probabilities": {
                    "HIGH": 0.34226,
                    "LOW": 0.000004,
                    "MEDIUM": 0.657736,
                },
                "input_features": {
                    "meal_count": 50,
                    "quantity_kg": 15.0,
                },
                "model_version": "foodbridge_urgency_v1_scaled",
                "predicted_at": now,
            }

            demand_data = {
                "ngo_id": ngo_id,
                "forecast_date": now.date() + timedelta(days=1),
                "predicted_meal_demand": 288.73,
                "input_features": {
                    "current_beneficiaries": 245,
                },
                "model_version": "foodbridge_ngo_demand_v1",
                "predicted_at": now,
            }

            # Select an unused historical date.
            history_date = now.date() - timedelta(days=1)

            while db.session.scalar(
                select(NGODailyDemand.id).where(
                    NGODailyDemand.ngo_id == ngo_id,
                    NGODailyDemand.demand_date == history_date,
                )
            ) is not None:
                history_date -= timedelta(days=1)

            history_data = {
                "ngo_id": ngo_id,
                "demand_date": history_date,
                "actual_meal_demand": 300,
                "planned_beneficiaries": 250,
                "daily_capacity_meals": 500,
                "is_holiday": False,
            }

            def urgency(**changes):
                return UrgencyPrediction(
                    **{**urgency_data, **changes}
                )

            def demand(**changes):
                return DemandPrediction(
                    **{**demand_data, **changes}
                )

            def history(**changes):
                return NGODailyDemand(
                    **{**history_data, **changes}
                )

            print("\nURGENCY PREDICTIONS")
            print("=" * 50)

            prediction = urgency()
            db.session.add(prediction)
            db.session.flush()

            check(
                prediction.id is not None,
                "Eligible prediction inserted",
            )

            db.session.refresh(prediction)

            check(
                prediction.urgency_level == "MEDIUM",
                "Urgency level retrieved",
            )

            check(
                prediction.confidence == 0.657736,
                "Confidence retrieved",
            )

            check(
                prediction.probabilities["MEDIUM"] == 0.657736,
                "JSON probabilities retrieved",
            )

            check(
                prediction.input_features["meal_count"] == 50,
                "Input feature snapshot retrieved",
            )

            for status in ("REVIEW", "REJECTED"):
                record = urgency(
                    eligibility_status=status,
                    urgency_level=None,
                    confidence=None,
                    probabilities=None,
                )

                db.session.add(record)
                db.session.flush()
                db.session.refresh(record)

                check(
                    record.id is not None,
                    f"{status} prediction inserted",
                )

                check(
                    record.urgency_level is None
                    and record.confidence is None
                    and record.probabilities is None,
                    f"{status} nullable fields preserved",
                )

            expect_rejection(
                lambda: urgency(urgency_level="INVALID"),
                "Invalid urgency level rejected",
            )

            expect_rejection(
                lambda: urgency(eligibility_status="INVALID"),
                "Invalid eligibility status rejected",
            )

            expect_rejection(
                lambda: urgency(confidence=-0.1),
                "Negative confidence rejected",
            )

            expect_rejection(
                lambda: urgency(confidence=1.1),
                "Confidence above one rejected",
            )

            expect_rejection(
                lambda: urgency(urgency_level=None),
                "Eligible prediction without urgency rejected",
            )

            expect_rejection(
                lambda: urgency(probabilities=None),
                "Eligible prediction without probabilities rejected",
            )

            expect_rejection(
                lambda: urgency(eligibility_status="REVIEW"),
                "Inconsistent review prediction rejected",
            )

            expect_rejection(
                lambda: urgency(donation_item_id=uuid4()),
                "Invalid donation item foreign key rejected",
            )

            print("\nNGO DEMAND PREDICTIONS")
            print("=" * 50)

            forecast = demand()
            db.session.add(forecast)
            db.session.flush()
            db.session.refresh(forecast)

            check(
                forecast.id is not None,
                "Demand prediction inserted",
            )

            check(
                forecast.predicted_meal_demand == 288.73,
                "Demand prediction retrieved",
            )

            check(
                forecast.input_features["current_beneficiaries"]
                == 245,
                "Demand feature snapshot retrieved",
            )

            second_forecast = demand(
                predicted_meal_demand=295.0
            )

            db.session.add(second_forecast)
            db.session.flush()

            check(
                forecast.id != second_forecast.id,
                "Multiple forecasts for same date supported",
            )

            expect_rejection(
                lambda: demand(predicted_meal_demand=-10.0),
                "Negative demand prediction rejected",
            )

            expect_rejection(
                lambda: demand(ngo_id=uuid4()),
                "Invalid forecast NGO foreign key rejected",
            )

            print("\nNGO DAILY DEMAND")
            print("=" * 50)

            daily = history()
            db.session.add(daily)
            db.session.flush()
            db.session.refresh(daily)

            check(
                daily.id is not None,
                "Daily demand inserted",
            )

            check(
                daily.actual_meal_demand == 300,
                "Actual demand retrieved",
            )

            check(
                daily.planned_beneficiaries == 250,
                "Planned beneficiaries retrieved",
            )

            check(
                daily.daily_capacity_meals == 500,
                "Daily capacity retrieved",
            )

            check(
                daily.is_holiday is False,
                "Holiday flag retrieved",
            )

            expect_rejection(
                lambda: history(),
                "Duplicate NGO and date rejected",
            )

            expect_rejection(
                lambda: history(
                    demand_date=history_date - timedelta(days=1),
                    actual_meal_demand=-1,
                ),
                "Negative actual demand rejected",
            )

            expect_rejection(
                lambda: history(
                    demand_date=history_date - timedelta(days=1),
                    planned_beneficiaries=-1,
                ),
                "Negative beneficiary count rejected",
            )

            expect_rejection(
                lambda: history(
                    demand_date=history_date - timedelta(days=1),
                    daily_capacity_meals=-1,
                ),
                "Negative daily capacity rejected",
            )

            expect_rejection(
                lambda: history(ngo_id=uuid4()),
                "Invalid historical NGO foreign key rejected",
            )

            print("\nCASCADE VERIFICATION")
            print("=" * 50)

            prediction_id = prediction.id
            donation_id = donation.id

            db.session.delete(donation)
            db.session.flush()
            db.session.expire_all()

            remaining = db.session.scalar(
                select(UrgencyPrediction.id).where(
                    UrgencyPrediction.donation_item_id == item_id
                )
            )

            check(
                remaining is None,
                "Urgency predictions cascade deleted",
            )

            remaining_item = db.session.scalar(
                select(DonationItem.id).where(
                    DonationItem.id == item_id
                )
            )

            check(
                remaining_item is None,
                "Donation item cascade deleted",
            )

            forecast_id = forecast.id
            history_id = daily.id

        finally:
            db.session.rollback()

        print("\nCLEANUP VERIFICATION")
        print("=" * 50)

        for model, record_id, label in (
            (Donation, donation_id, "Temporary donation"),
            (UrgencyPrediction, prediction_id, "Urgency prediction"),
            (DemandPrediction, forecast_id, "Demand prediction"),
            (NGODailyDemand, history_id, "Historical demand"),
        ):
            remaining = db.session.scalar(
                select(model.id).where(model.id == record_id)
            )

            check(
                remaining is None,
                f"{label} removed by rollback",
            )

        db.session.rollback()

    print("\n" + "=" * 50)
    print("PREDICTION DATABASE VERIFICATION")
    print("=" * 50)
    print(f"Passed: {passed}")
    print(f"Failed: {failed}")
    print(f"Total: {passed + failed}")

    if failed:
        print("STATUS: PREDICTION_MODELS_FAILED")
        raise SystemExit(1)

    print("STATUS: PREDICTION_MODELS_VERIFIED")


if __name__ == "__main__":
    main()