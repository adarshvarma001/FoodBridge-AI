"""Authentication coverage for every new administration route."""

from uuid import uuid4

import pytest


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/dashboard/summary"),
        ("GET", "/dashboard/trends"),
        ("GET", "/users"),
        ("GET", "/users/{id}"),
        ("PATCH", "/users/{id}/status"),
        ("GET", "/donations"),
        ("GET", "/donations/{id}"),
        ("GET", "/ngos"),
        ("GET", "/volunteers"),
        ("GET", "/reports/impact"),
        ("GET", "/reports/agents"),
        ("GET", "/reports/logistics"),
        ("GET", "/monitoring/exceptions"),
    ],
)
def test_platform_routes_require_authentication(client, method, path):
    response = client.open(f"/api/v1/admin{path.format(id=uuid4())}", method=method)
    assert response.status_code == 401
