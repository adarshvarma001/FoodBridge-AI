"""Explicit authorized donation workflow trigger."""

from flask import Blueprint, g, request

from app.core.exceptions import ValidationError
from app.core.responses import success_response
from app.models import UserRole
from app.modules.agents.history import get_execution, list_executions
from app.modules.agents.orchestrator import run_donation_workflow
from app.modules.agents.schemas import ExecutionQuerySchema
from app.modules.auth.decorators import roles_required

agents_bp = Blueprint("agents", __name__)


def _history_filters():
    if any(len(request.args.getlist(key)) != 1 for key in request.args):
        raise ValidationError("Duplicate query parameters are not permitted.")
    return ExecutionQuerySchema().load(request.args.to_dict())


@agents_bp.get("/donations/<uuid:donation_id>/executions")
@roles_required(UserRole.DONOR, UserRole.ADMIN)
def donation_executions(donation_id):
    return success_response(
        "Execution history retrieved.",
        list_executions(g.current_user, _history_filters(), donation_id=donation_id),
    )


@agents_bp.get("/executions/<uuid:execution_id>")
@roles_required(UserRole.DONOR, UserRole.ADMIN)
def execution_detail(execution_id):
    return success_response(
        "Execution retrieved.", get_execution(g.current_user, execution_id)
    )


@agents_bp.get("/executions")
@roles_required(UserRole.ADMIN)
def all_executions():
    return success_response(
        "Execution history retrieved.",
        list_executions(g.current_user, _history_filters()),
    )


@agents_bp.post("/donations/<uuid:donation_id>/process")
@roles_required(UserRole.DONOR)
def process_donation(donation_id):
    payload = request.get_json() if request.data else {}
    if not isinstance(payload, dict) or payload or request.args:
        raise ValidationError(
            "Workflow trigger requires an empty JSON object and no query parameters."
        )
    return success_response(
        "Donation workflow processed.",
        run_donation_workflow(g.current_user, donation_id),
    )
