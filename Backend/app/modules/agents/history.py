"""Read-only, scoped execution history using a public field allowlist."""

from uuid import UUID

from sqlalchemy import select

from app.core.exceptions import ForbiddenError, NotFoundError
from app.extensions import db
from app.models import AgentExecution, Donation, DonationStatus, User
from app.modules.agents.tools import TOOL_ACTIONS
from app.modules.allocation.services import _allocation_scope

AGENT_NAMES = frozenset(
    {"orchestrator", *(agent for agent, _, _ in TOOL_ACTIONS.values())}
)
ACTIONS = frozenset({"workflow", *TOOL_ACTIONS})
STATUSES = ("RUNNING", "COMPLETED", "BLOCKED", "FAILED")
ERRORS = frozenset(
    {
        "ABANDONED_EXECUTION",
        "LLM_UNAVAILABLE",
        "INVALID_WORKFLOW_RESPONSE",
        "WORKFLOW_DATABASE_ERROR",
        "VALIDATION_ERROR",
        "CONFLICT",
        "FORBIDDEN",
        "NOT_FOUND",
        "SERVICE_UNAVAILABLE",
    }
)
REASONS = frozenset(
    {
        "PERSISTED_STATE_REQUIRES_NO_PROCESSING",
        "DURATION_LIMIT",
        "TOOL_LIMIT",
        "MODEL_STOPPED",
        "REQUEST_LIMIT",
        "EXECUTION_STOPPED",
        "ABANDONED_EXECUTION",
        "AWAITING_NGO_RESPONSES",
        "ALLOCATION_ALREADY_PERSISTED",
        "NO_ELIGIBLE_VOLUNTEER",
        "NO_ACCEPTED_UNASSIGNED_ALLOCATION",
        "VOLUNTEER_UNAVAILABLE_OR_INSUFFICIENT_CAPACITY",
    }
)
COUNTS = (
    "requests",
    "tool_executions",
    "candidate_count",
    "eligible_volunteer_count",
    "item_count",
    "allocation_count",
    "remaining_meals",
    "original_meals",
    "allocated_meals",
    "usable_remaining_item_count",
)


def _pick(value, choices):
    return value if isinstance(value, str) and value in choices else None


def _counts(value, keys):
    if not isinstance(value, dict):
        return {}
    return {
        key: value[key]
        for key in keys
        if type(value.get(key)) is int and value[key] >= 0
    }


def serialize_execution(row: AgentExecution) -> dict:
    """Expose observable facts. Historical JSON and text are not trusted wholesale."""
    data = row.output_data if isinstance(row.output_data, dict) else {}
    result = _counts(data, COUNTS)
    result.update(_counts(data.get("allocation_summary"), COUNTS))
    for key, choices in (
        ("reason", REASONS),
        ("donation_status", {status.value for status in DonationStatus}),
        ("outcome", {"READY", "ASSIGNED", "BLOCKED"}),
        ("eligibility_status", {"ELIGIBLE", "INELIGIBLE"}),
        ("urgency_level", {"LOW", "MEDIUM", "HIGH"}),
    ):
        if (safe := _pick(data.get(key), choices)) is not None:
            result[key] = safe
    action = _pick(row.action, ACTIONS) or "unrecognized_action"
    status = _pick(row.status, STATUSES) or "FAILED"
    return {
        "id": str(row.id),
        "workflow_id": str(row.workflow_id),
        "donation_id": str(row.donation_id) if row.donation_id else None,
        "agent_name": _pick(row.agent_name, AGENT_NAMES) or "unrecognized_agent",
        "action": action,
        "status": status,
        "outcome": result,
        "decision_summary": f"Recorded {action.replace('_', ' ')} as {status.lower()}.",
        "error_category": _pick(row.error_category, ERRORS)
        or ("UNKNOWN_ERROR" if row.error_category else None),
        "token_usage": _counts(
            row.token_usage, ("prompt_tokens", "completion_tokens", "total_tokens")
        )
        or None,
        "execution_time_ms": row.execution_time_ms,
        "created_at": row.created_at.isoformat(),
        "updated_at": row.updated_at.isoformat(),
    }


def _scope(actor):
    user, profile = _allocation_scope(actor)
    if user.role == "ADMIN":
        return select(AgentExecution), user, None
    if user.role != "DONOR":
        raise ForbiddenError("Agent execution history requires donor or admin access.")
    return (
        (
            select(AgentExecution)
            .join(Donation, Donation.id == AgentExecution.donation_id)
            .where(Donation.donor_id == profile.id)
        ),
        user,
        profile,
    )


def list_executions(
    actor: User, filters: dict, *, donation_id: UUID | None = None
) -> dict:
    statement, user, profile = _scope(actor)
    if donation_id is None:
        if user.role != "ADMIN":
            raise ForbiddenError("Only admins can list all execution records.")
    else:
        donation = db.session.get(Donation, donation_id)
        if donation is None or (
            profile is not None and donation.donor_id != profile.id
        ):
            raise NotFoundError("Donation not found.")
        statement = statement.where(AgentExecution.donation_id == donation_id)
    for name in ("status", "agent_name", "action"):
        if name in filters:
            statement = statement.where(getattr(AgentExecution, name) == filters[name])
    pagination = db.paginate(
        statement.order_by(AgentExecution.created_at.desc(), AgentExecution.id),
        page=filters["page"],
        per_page=filters["per_page"],
        max_per_page=100,
        error_out=False,
    )
    return {
        "executions": [serialize_execution(row) for row in pagination.items],
        "pagination": {
            "page": pagination.page,
            "per_page": pagination.per_page,
            "total": pagination.total,
            "total_pages": pagination.pages,
        },
    }


def get_execution(actor: User, execution_id: UUID) -> dict:
    statement, _, _ = _scope(actor)
    row = db.session.scalar(statement.where(AgentExecution.id == execution_id))
    if row is None:
        raise NotFoundError("Agent execution not found.")
    return serialize_execution(row)
