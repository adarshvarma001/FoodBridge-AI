"""Feature extraction for FoodBridge AI models."""

from datetime import UTC, datetime, timedelta, timezone

from app.modules.donations.models import Donation, DonationItem

IST = timezone(timedelta(hours=5, minutes=30))


def extract_urgency_features(
    donation: Donation,
    item: DonationItem,
    *,
    now: datetime | None = None,
) -> dict:
    """Convert a donation item into urgency model input."""

    if now is None:
        now = datetime.now(UTC)

    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("Reference timestamp must be timezone-aware.")

    now = now.astimezone(UTC)

    food_age_hours = (now - item.prepared_at).total_seconds() / 3600

    remaining_usable_hours = (item.usable_until - now).total_seconds() / 3600

    pickup_deadline_hours = (donation.pickup_deadline - now).total_seconds() / 3600

    preparation_hour = item.prepared_at.astimezone(IST).hour

    return {
        "food_type": item.food_type,
        "food_category": item.food_category,
        "quantity_kg": float(item.quantity_kg),
        "meal_count": item.meal_count,
        "food_age_hours": float(food_age_hours),
        "storage_condition": item.storage_condition,
        "remaining_usable_hours": float(remaining_usable_hours),
        "pickup_deadline_hours": float(pickup_deadline_hours),
        "packaging_type": item.packaging_type,
        "preparation_hour": preparation_hour,
    }
