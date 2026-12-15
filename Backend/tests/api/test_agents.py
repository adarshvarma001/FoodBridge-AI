"""Workflow endpoint registration and unauthenticated access."""

from uuid import uuid4

import pytest


@pytest.mark.parametrize(
    "suffix", ["/executions", "/executions/{id}", "/donations/{id}/executions"]
)
def test_execution_history_requires_authentication(client, suffix):
    assert client.get(f"/api/v1/agents{suffix.format(id=uuid4())}").status_code == 401


def test_workflow_requires_authentication(client):
    response = client.post(f"/api/v1/agents/donations/{uuid4()}/process", json={})
    assert response.status_code == 401


def test_workflow_route_is_post_only(client):
    response = client.get(f"/api/v1/agents/donations/{uuid4()}/process")
    assert response.status_code == 405
