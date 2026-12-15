"""Centralized donation lifecycle and status transition rules."""

from datetime import UTC, datetime

from app.core.exceptions import ConflictError
from app.modules.donations.models import Donation, DonationStatus

ALLOWED_TRANSITIONS = {
    DonationStatus.CREATED: frozenset(
        {
            DonationStatus.PRIORITIZED,
            DonationStatus.CANCELLED,
            DonationStatus.EXPIRED,
            DonationStatus.REJECTED,
        }
    ),
    DonationStatus.PRIORITIZED: frozenset(
        {
            DonationStatus.MATCHED,
            DonationStatus.CANCELLED,
            DonationStatus.EXPIRED,
            DonationStatus.REJECTED,
        }
    ),
    DonationStatus.MATCHED: frozenset(
        {
            DonationStatus.ALLOCATED,
            DonationStatus.CANCELLED,
            DonationStatus.EXPIRED,
        }
    ),
    DonationStatus.ALLOCATED: frozenset(
        {
            DonationStatus.ACCEPTED,
            DonationStatus.EXPIRED,
            DonationStatus.FAILED,
        }
    ),
    DonationStatus.ACCEPTED: frozenset(
        {
            DonationStatus.VOLUNTEER_ASSIGNED,
            DonationStatus.EXPIRED,
            DonationStatus.FAILED,
        }
    ),
    DonationStatus.VOLUNTEER_ASSIGNED: frozenset(
        {
            DonationStatus.PICKED_UP,
            DonationStatus.EXPIRED,
            DonationStatus.FAILED,
        }
    ),
    DonationStatus.PICKED_UP: frozenset(
        {
            DonationStatus.IN_TRANSIT,
            DonationStatus.FAILED,
        }
    ),
    DonationStatus.IN_TRANSIT: frozenset(
        {
            DonationStatus.DELIVERED,
            DonationStatus.FAILED,
        }
    ),
    DonationStatus.DELIVERED: frozenset(
        {
            DonationStatus.COMPLETED,
            DonationStatus.FAILED,
        }
    ),
    DonationStatus.COMPLETED: frozenset(),
    DonationStatus.CANCELLED: frozenset(),
    DonationStatus.EXPIRED: frozenset(),
    DonationStatus.REJECTED: frozenset(),
    DonationStatus.FAILED: frozenset(),
}


TERMINAL_STATUSES = frozenset(
    {
        DonationStatus.COMPLETED,
        DonationStatus.CANCELLED,
        DonationStatus.EXPIRED,
        DonationStatus.REJECTED,
        DonationStatus.FAILED,
    }
)


PRE_PICKUP_STATUSES = frozenset(
    {
        DonationStatus.CREATED,
        DonationStatus.PRIORITIZED,
        DonationStatus.MATCHED,
        DonationStatus.ALLOCATED,
        DonationStatus.ACCEPTED,
        DonationStatus.VOLUNTEER_ASSIGNED,
    }
)


def get_allowed_transitions(
    status: str | DonationStatus,
) -> list[str]:
    """Return the permitted next statuses."""

    current_status = DonationStatus(status)

    return sorted(
        next_status.value for next_status in ALLOWED_TRANSITIONS[current_status]
    )


def is_terminal_status(
    status: str | DonationStatus,
) -> bool:
    """Determine whether a donation has reached a terminal state."""

    return DonationStatus(status) in TERMINAL_STATUSES


def can_transition(
    current_status: str | DonationStatus,
    target_status: str | DonationStatus,
) -> bool:
    """Determine whether a status transition is permitted."""

    current = DonationStatus(current_status)
    target = DonationStatus(target_status)

    return target in ALLOWED_TRANSITIONS[current]


def is_donation_expired(
    donation: Donation,
    *,
    now: datetime | None = None,
) -> bool:
    """Check whether a pre-pickup donation has expired."""

    current_status = DonationStatus(donation.status)

    if current_status not in PRE_PICKUP_STATUSES:
        return False

    if now is None:
        now = datetime.now(UTC)

    if donation.pickup_deadline <= now:
        return True

    return any(item.usable_until <= now for item in donation.items)


def transition_donation(
    donation: Donation,
    target_status: str | DonationStatus,
) -> bool:
    """Apply a valid lifecycle transition without committing."""

    current = DonationStatus(donation.status)
    target = DonationStatus(target_status)

    if current == target:
        return False

    if not can_transition(current, target):
        raise ConflictError(
            f"Invalid donation transition: {current.value} to {target.value}."
        )

    if target == DonationStatus.EXPIRED:
        if not is_donation_expired(donation):
            raise ConflictError("The donation has not expired.")

    elif (
        current in PRE_PICKUP_STATUSES
        and target not in TERMINAL_STATUSES
        and is_donation_expired(donation)
    ):
        raise ConflictError(
            "Expired donations cannot progress through the redistribution workflow."
        )

    donation.status = target.value

    return True
