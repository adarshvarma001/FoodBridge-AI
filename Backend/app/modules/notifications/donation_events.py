"""Emit donor inbox events only when a persisted workflow changes state."""

from app.extensions import db
from app.modules.donations.lifecycle import transition_donation
from app.modules.donors.models import DonorProfile
from app.modules.notifications.services import create_notification

NOTIFIED_STATES = frozenset({"PRIORITIZED", "REJECTED", "EXPIRED", "COMPLETED"})


def transition_with_notification(donation, target_status) -> bool:
    changed = transition_donation(donation, target_status)
    if changed and donation.status in NOTIFIED_STATES:
        donor = db.session.get(DonorProfile, donation.donor_id)
        create_notification(donor.user_id, f"DONATION_{donation.status}")
    return changed
