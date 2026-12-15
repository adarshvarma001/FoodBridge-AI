"""Delivery schema boundaries and supported workflow actions."""

from uuid import uuid4

import pytest
from marshmallow import ValidationError

from app.modules.agents.tools import validate_tool_call
from app.modules.delivery.schemas import AssignmentSchema, DeliveryListSchema


@pytest.mark.parametrize("value", ["invalid", 42, [], None])
def test_invalid_assignment_identity(value):
    with pytest.raises(ValidationError):
        AssignmentSchema().load({"volunteer_id": value})


@pytest.mark.parametrize("page,per_page", [(0, 20), (1, 101), (1, 0)])
def test_invalid_delivery_pagination(page, per_page):
    with pytest.raises(ValidationError):
        DeliveryListSchema().load({"page": page, "per_page": per_page})


@pytest.mark.parametrize("action", ["pickup", "deliver", "confirm"])
def test_model_cannot_attest_physical_custody(action):
    from app.core.exceptions import ValidationError as AppValidationError

    with pytest.raises(AppValidationError):
        validate_tool_call(action, {})


def test_assignment_cannot_override_actor():
    with pytest.raises(ValidationError):
        AssignmentSchema().load(
            {"volunteer_id": str(uuid4()), "actor_id": str(uuid4())}
        )
