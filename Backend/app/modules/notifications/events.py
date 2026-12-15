"""Fixed notification content. No request or provider text is interpolated."""

EVENTS = {
    "ACCOUNT_ACTIVATED": ("Account activated", "Your account is now active."),
    "ACCOUNT_DEACTIVATED": ("Account deactivated", "Your account is no longer active."),
    "PROFILE_VERIFIED": ("Profile verified", "Your profile is now verified."),
    "PROFILE_VERIFICATION_REVOKED": (
        "Verification removed",
        "Your profile is no longer verified.",
    ),
    "DONATION_PRIORITIZED": (
        "Donation prioritized",
        "Your donation is eligible and ready for allocation.",
    ),
    "DONATION_REJECTED": (
        "Donation rejected",
        "Your donation did not meet redistribution eligibility requirements.",
    ),
    "DONATION_EXPIRED": (
        "Donation expired",
        "Your donation can no longer be picked up.",
    ),
    "DONATION_COMPLETED": (
        "Donation complete",
        "All accepted deliveries for your donation have been confirmed.",
    ),
    "ALLOCATION_CREATED": (
        "New allocation",
        "An allocation is awaiting your response.",
    ),
    "ALLOCATION_ACCEPTED": (
        "Allocation accepted",
        "An NGO accepted an allocation from your donation.",
    ),
    "ALLOCATION_REJECTED": (
        "Allocation rejected",
        "An NGO declined an allocation from your donation.",
    ),
    "ALLOCATION_EXPIRED": (
        "Allocation expired",
        "An allocation expired before dispatch.",
    ),
    "VOLUNTEER_ASSIGNED": (
        "Volunteer assigned",
        "A volunteer has been assigned to the delivery.",
    ),
    "VOLUNTEER_REASSIGNED": (
        "Volunteer reassigned",
        "A new volunteer has been assigned to the delivery.",
    ),
    "ASSIGNMENT_REMOVED": (
        "Assignment removed",
        "You are no longer assigned to this delivery.",
    ),
    "DELIVERY_PICKED_UP": ("Food picked up", "The allocated food has been collected."),
    "DELIVERY_IN_TRANSIT": ("Delivery in transit", "The allocated food is on its way."),
    "DELIVERY_DELIVERED": (
        "Food delivered",
        "The volunteer reported delivery. NGO confirmation is pending.",
    ),
    "DELIVERY_CONFIRMED": (
        "Receipt confirmed",
        "The NGO confirmed receipt of the allocated food.",
    ),
    "DELIVERY_FAILED": ("Delivery failed", "The delivery was reported as failed."),
    "DELIVERY_EXPIRED": (
        "Food expired",
        "Food expiry prevented this delivery from completing.",
    ),
}
