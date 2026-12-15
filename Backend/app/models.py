"""Central registry for FoodBridge AI database models."""

from app.modules.agents.models import AgentExecution
from app.modules.allocation.models import (
    Allocation,
    AllocationItem,
    AllocationStatus,
)
from app.modules.delivery.models import DeliveryEvent, DeliveryTask
from app.modules.donations.models import (
    Donation,
    DonationItem,
    DonationStatus,
)
from app.modules.donors.models import DonorProfile
from app.modules.inventory.models import NGOInventory
from app.modules.locations.models import Address, City
from app.modules.ngos.models import NGOProfile
from app.modules.notifications.models import Notification
from app.modules.predictions.models import (
    DemandPrediction,
    EligibilityStatus,
    NGODailyDemand,
    UrgencyLevel,
    UrgencyPrediction,
)
from app.modules.users.models import User, UserRole
from app.modules.volunteers.models import VolunteerProfile

__all__ = [
    "Address",
    "AgentExecution",
    "Allocation",
    "AllocationItem",
    "AllocationStatus",
    "City",
    "DeliveryEvent",
    "DeliveryTask",
    "DemandPrediction",
    "Donation",
    "DonationItem",
    "DonationStatus",
    "DonorProfile",
    "EligibilityStatus",
    "NGODailyDemand",
    "NGOInventory",
    "NGOProfile",
    "Notification",
    "UrgencyLevel",
    "UrgencyPrediction",
    "User",
    "UserRole",
    "VolunteerProfile",
]
