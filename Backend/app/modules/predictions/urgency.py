"""Donation urgency prediction and persistence services."""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.core.exceptions import (
    ConflictError,
    NotFoundError,
    ServiceUnavailableError,
)
from app.extensions import db
from app.ml.features import extract_urgency_features
from app.ml.loader import get_urgency_predictor
from app.models import (
    Donation,
    DonationItem,
    DonationStatus,
    UrgencyPrediction,
)
from app.modules.donations.lifecycle import (
    is_donation_expired,
)
from app.modules.notifications.donation_events import transition_with_notification

URGENCY_PRIORITY = {
    "LOW": 1,
    "MEDIUM": 2,
    "HIGH": 3,
}

PREDICTABLE_STATUSES = {
    DonationStatus.CREATED.value,
    DonationStatus.PRIORITIZED.value,
}


def serialize_urgency_prediction(
    prediction: UrgencyPrediction,
) -> dict:
    """Serialize a persisted urgency prediction."""

    return {
        "id": str(prediction.id),
        "donation_item_id": str(prediction.donation_item_id),
        "urgency_level": prediction.urgency_level,
        "eligibility_status": prediction.eligibility_status,
        "confidence": prediction.confidence,
        "probabilities": prediction.probabilities,
        "input_features": prediction.input_features,
        "model_version": prediction.model_version,
        "predicted_at": prediction.predicted_at.isoformat(),
        "created_at": prediction.created_at.isoformat(),
    }


def aggregate_urgency_results(results: list[dict]) -> dict:
    """Aggregate item-level predictions conservatively."""

    if not results:
        raise ConflictError("Donation contains no food items.")

    statuses = {result["eligibility_status"] for result in results}

    if "REJECTED" in statuses:
        eligibility_status = "REJECTED"
        urgency_level = None

    elif "REVIEW" in statuses:
        eligibility_status = "REVIEW"
        urgency_level = None

    elif statuses == {"ELIGIBLE"}:
        eligibility_status = "ELIGIBLE"

        urgency_level = max(
            (result["urgency_level"] for result in results),
            key=URGENCY_PRIORITY.__getitem__,
        )

    else:
        raise ServiceUnavailableError("Unexpected urgency prediction result.")

    return {
        "eligibility_status": eligibility_status,
        "eligible": eligibility_status == "ELIGIBLE",
        "urgency_level": urgency_level,
        "total_items": len(results),
        "eligible_items": sum(
            result["eligibility_status"] == "ELIGIBLE" for result in results
        ),
        "review_items": sum(
            result["eligibility_status"] == "REVIEW" for result in results
        ),
        "rejected_items": sum(
            result["eligibility_status"] == "REJECTED" for result in results
        ),
    }


def predict_donation_urgency(
    donation_id: UUID,
    *,
    apply_lifecycle: bool = False,
) -> dict:
    """Generate and persist predictions for a donation."""

    try:
        statement = (
            select(Donation)
            .options(selectinload(Donation.items))
            .where(Donation.id == donation_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        donation = db.session.scalar(statement)

        if donation is None:
            raise NotFoundError("Donation not found.")

        if donation.status not in PREDICTABLE_STATUSES:
            raise ConflictError(
                "Urgency prediction is not permitted for the current donation status."
            )

        if not donation.items:
            raise ConflictError("Donation contains no food items.")

        now = datetime.now(UTC)

        try:
            predictor = get_urgency_predictor()

        except Exception as exc:
            raise ServiceUnavailableError("Urgency model is unavailable.") from exc

        predictions = []
        inference_results = []

        for item in donation.items:
            features = extract_urgency_features(
                donation,
                item,
                now=now,
            )

            # Respect the existing donation lifecycle.
            if donation.pickup_deadline <= now:
                result = {
                    "eligibility_status": "REJECTED",
                    "urgency_level": None,
                    "confidence": None,
                    "probabilities": None,
                    "model_version": predictor.version,
                    "reason": "Pickup deadline has passed.",
                    "warnings": [],
                    "errors": ["Donation pickup window expired."],
                    "delivery_time_available": None,
                }

            elif item.usable_until <= now:
                result = {
                    "eligibility_status": "REJECTED",
                    "urgency_level": None,
                    "confidence": None,
                    "probabilities": None,
                    "model_version": predictor.version,
                    "reason": "Reported usable time has expired.",
                    "warnings": [],
                    "errors": ["Food item expired."],
                    "delivery_time_available": 0.0,
                }

            else:
                try:
                    result = predictor.predict(features)

                except Exception as exc:
                    raise ServiceUnavailableError("Urgency prediction failed.") from exc

            prediction = UrgencyPrediction(
                donation_item_id=item.id,
                urgency_level=result["urgency_level"],
                eligibility_status=result["eligibility_status"],
                confidence=result["confidence"],
                probabilities=result["probabilities"],
                input_features=features,
                model_version=result["model_version"],
                predicted_at=now,
            )

            db.session.add(prediction)

            predictions.append(prediction)
            inference_results.append(result)

        summary = aggregate_urgency_results(inference_results)

        if apply_lifecycle:
            if is_donation_expired(donation):
                transition_with_notification(
                    donation,
                    DonationStatus.EXPIRED,
                )

            elif summary["eligibility_status"] == "REJECTED":
                transition_with_notification(
                    donation,
                    DonationStatus.REJECTED,
                )

            elif summary["eligibility_status"] == "ELIGIBLE":
                transition_with_notification(
                    donation,
                    DonationStatus.PRIORITIZED,
                )

        db.session.flush()

        items = []

        for prediction, result in zip(
            predictions,
            inference_results,
            strict=True,
        ):
            items.append(
                {
                    **serialize_urgency_prediction(prediction),
                    "reason": result["reason"],
                    "warnings": result["warnings"],
                    "errors": result["errors"],
                    "delivery_time_available": result["delivery_time_available"],
                }
            )

        response = {
            "donation_id": str(donation.id),
            "donation_status": donation.status,
            "predicted_at": now.isoformat(),
            "model_version": predictor.version,
            "summary": summary,
            "items": items,
        }

        db.session.commit()

        return response

    except Exception:
        db.session.rollback()
        raise


def get_donation_urgency_history(
    donation_id: UUID,
) -> list[dict]:
    """Retrieve prediction history for existing donation items."""

    donation = db.session.get(Donation, donation_id)

    if donation is None:
        raise NotFoundError("Donation not found.")

    statement = (
        select(UrgencyPrediction)
        .join(
            DonationItem,
            UrgencyPrediction.donation_item_id == DonationItem.id,
        )
        .where(DonationItem.donation_id == donation_id)
        .order_by(
            UrgencyPrediction.predicted_at.desc(),
            UrgencyPrediction.id.desc(),
        )
    )

    predictions = db.session.scalars(statement).all()

    return [serialize_urgency_prediction(prediction) for prediction in predictions]
