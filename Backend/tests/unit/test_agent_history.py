"""Execution serialization is safe even for legacy or malformed records."""

from datetime import UTC, datetime
from uuid import uuid4

from app.models import AgentExecution
from app.modules.agents.history import serialize_execution


def test_public_history_projects_only_observable_fields():
    row = AgentExecution(
        id=uuid4(),
        workflow_id=uuid4(),
        donation_id=uuid4(),
        agent_name="orchestrator",
        action="workflow",
        status="COMPLETED",
        input_data={"api_key": "PRIVATE_MARKER"},
        reasoning_summary="PRIVATE_MARKER",
        error_category="PRIVATE_MARKER",
        execution_time_ms=12,
        output_data={
            "requests": 3,
            "reason": "AWAITING_NGO_RESPONSES",
            "allocation_summary": {"remaining_meals": 5, "ngo_name": "PRIVATE_MARKER"},
            "provider_response": "PRIVATE_MARKER",
        },
        token_usage={"prompt_tokens": 51, "completion_tokens": "PRIVATE_MARKER"},
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )
    result = serialize_execution(row)
    assert result["outcome"] == {
        "requests": 3,
        "remaining_meals": 5,
        "reason": "AWAITING_NGO_RESPONSES",
    }
    assert result["error_category"] == "UNKNOWN_ERROR"
    assert result["token_usage"] == {"prompt_tokens": 51}
    assert str(row.workflow_id) == result["workflow_id"]
    assert "PRIVATE_MARKER" not in str(result)
