"""Donation-scoped tools. Actor and resource identity never come from the model."""

from copy import deepcopy
from uuid import UUID

from app.core.exceptions import ConflictError, ForbiddenError, ValidationError
from app.extensions import db
from app.models import Donation, User
from app.modules.allocation import matching
from app.modules.allocation.services import (
    _require_donation_access,
    allocate_donation,
    get_donation_allocations,
    resolve_remaining_donation_supply,
)
from app.modules.delivery import services as delivery
from app.modules.predictions.services import (
    generate_urgency_prediction,
    get_latest_urgency_prediction,
)

TOOL_ACTIONS = {
    "inspect_logistics": (
        "monitoring",
        False,
        "Inspect delivery progress and safe recovery options.",
    ),
    "discover_volunteers": (
        "logistics",
        False,
        "Check availability for the next accepted allocation.",
    ),
    "assign_volunteer": (
        "logistics",
        True,
        "Assign the nearest eligible volunteer to the next accepted allocation.",
    ),
    "inspect_workflow": ("monitoring", False, "Inspect persisted workflow state."),
    "inspect_supply": (
        "allocation",
        False,
        "Inspect arithmetic remaining donation supply.",
    ),
    "evaluate_demand": (
        "demand",
        False,
        "Evaluate current effective demand of nearby compatible NGOs.",
    ),
    "inspect_donation": ("monitoring", False, "Inspect the current donation state."),
    "predict_urgency": ("urgency", True, "Predict urgency for a CREATED donation."),
    "read_urgency": ("urgency", False, "Read the latest stored urgency result."),
    "rank_candidates": (
        "matching",
        False,
        "Evaluate compatibility, effective demand and rank nearby NGOs.",
    ),
    "allocate_donation": (
        "allocation",
        True,
        "Reserve food using the transactional allocation service.",
    ),
    "read_allocations": (
        "allocation",
        False,
        "Read existing reservations and remaining source supply.",
    ),
}


def tool_definitions() -> list[dict]:
    """No model-supplied identity, resource IDs or arbitrary query arguments."""
    return [
        {
            "type": "function",
            "function": {
                "name": name,
                "description": description,
                "parameters": {
                    "type": "object",
                    "properties": {},
                    "required": [],
                    "additionalProperties": False,
                },
            },
        }
        for name, (_, _, description) in TOOL_ACTIONS.items()
    ]


def validate_tool_call(name: str, arguments: dict) -> None:
    if not isinstance(name, str) or name not in TOOL_ACTIONS:
        raise ValidationError("Unknown workflow tool.")
    if not isinstance(arguments, dict) or arguments:
        raise ValidationError(
            "This workflow tool accepts an empty argument object only."
        )


class DonationTools:
    """Server-bound context; fresh authorization is enforced for every action."""

    def __init__(self, actor_id: UUID, donation_id: UUID):
        self.actor_id = actor_id
        self.donation_id = donation_id
        self.completed_writes: set[str] = set()

    def authorize(self):
        actor = db.session.get(User, self.actor_id, populate_existing=True)
        donation = db.session.get(Donation, self.donation_id, populate_existing=True)
        if actor is None or donation is None:
            raise ForbiddenError("Workflow resource is unavailable.")
        _require_donation_access(actor, donation, initiate=True)
        return actor, donation

    def execute(self, name: str, arguments: dict) -> dict:
        validate_tool_call(name, arguments)
        actor, donation = self.authorize()
        if TOOL_ACTIONS[name][1] and name in self.completed_writes:
            raise ConflictError(
                "State-changing tool already completed in this workflow."
            )
        if name in {"inspect_logistics", "discover_volunteers", "assign_volunteer"}:
            result = self._logistics(actor, donation, name)
        elif name in {"inspect_donation", "inspect_workflow"}:
            result = {"status": donation.status, "item_count": len(donation.items)}
        elif name == "inspect_supply":
            supply = resolve_remaining_donation_supply(donation.id)
            result = {
                key: str(value) if key.endswith("_kg") else value
                for key, value in supply.items()
                if key
                in {
                    "original_meals",
                    "original_quantity_kg",
                    "allocated_meals",
                    "allocated_quantity_kg",
                    "remaining_meals",
                    "remaining_quantity_kg",
                    "usable_remaining_item_count",
                    "eligibility_checked",
                }
            }
        elif name == "predict_urgency":
            if donation.status != "CREATED":
                raise ConflictError("Urgency generation requires a CREATED donation.")
            generate_urgency_prediction(actor, donation.id)
            result = self._urgency(actor)
        elif name == "read_urgency":
            result = self._urgency(actor)
        elif name in {"rank_candidates", "evaluate_demand"}:
            response = matching.match_donation(donation.id, candidate_limit=10)
            # Explicit field selection keeps names, addresses and notes off the provider.
            result = {
                "candidate_count": response["ranked_candidate_count"],
                "candidates": [
                    {
                        key: row[key]
                        for key in (
                            "rank",
                            "distance_km",
                            "matching_score",
                            "allocatable_meals",
                        )
                    }
                    for row in response["candidates"]
                ],
            }
            if name == "evaluate_demand":
                result["demand"] = [
                    {
                        key: row["demand"][key]
                        for key in (
                            "effective_demand_meals",
                            "remaining_capacity_meals",
                            "available_inventory_meals",
                            "incoming_reserved_meals",
                        )
                    }
                    for row in response["candidates"]
                ]
        elif name == "allocate_donation":
            allocate_donation(actor, donation.id, candidate_limit=10)
            result = self._allocations(actor)
        else:
            result = self._allocations(actor)
        if TOOL_ACTIONS[name][1]:
            self.completed_writes.add(name)
        return deepcopy(result)

    def _logistics(self, actor, donation, name):
        status = delivery.logistics_status(actor, donation.id)
        identity = status.pop("next_allocation_id")
        if name == "inspect_logistics":
            return status
        if identity is None:
            return {"outcome": "BLOCKED", "reason": "NO_ACCEPTED_UNASSIGNED_ALLOCATION"}
        if name == "assign_volunteer":
            result = delivery.assign_volunteer(actor, identity)
            return {key: result[key] for key in ("outcome", "reason") if key in result}
        result = delivery.discover_volunteers(actor, identity)
        return {
            "outcome": result["outcome"],
            "reason": result["reason"],
            "eligible_volunteer_count": len(result["candidates"]),
        }

    def _urgency(self, actor):
        response = get_latest_urgency_prediction(actor, self.donation_id)
        return {
            "eligibility_status": response["summary"]["eligibility_status"],
            "urgency_level": response["summary"]["urgency_level"],
            "complete_batch": response["complete_batch"],
            "is_stale": response["is_stale"],
        }

    def _allocations(self, actor):
        response = get_donation_allocations(actor, self.donation_id)
        supply = resolve_remaining_donation_supply(self.donation_id)
        return {
            "status": response["donation_status"],
            "allocation_count": len(response["allocations"]),
            "remaining_meals": supply["remaining_meals"],
            "remaining_quantity_kg": str(supply["remaining_quantity_kg"]),
        }
