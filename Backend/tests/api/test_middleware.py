"""API tests for request tracing and CORS."""

from uuid import UUID

import pytest

pytestmark = pytest.mark.api

ENDPOINT = "/api/v1/health/live"


def test_request_id_header(client):
    response = client.get(ENDPOINT)

    assert "X-Request-ID" in response.headers


def test_request_id_uuid(client):
    response = client.get(ENDPOINT)

    request_id = response.headers["X-Request-ID"]

    assert str(UUID(request_id)) == request_id


def test_request_id_unique(client):
    first = client.get(ENDPOINT)
    second = client.get(ENDPOINT)

    assert first.headers["X-Request-ID"] != second.headers["X-Request-ID"]


def test_request_id_body_matches_header(client):
    response = client.get(ENDPOINT)

    assert response.get_json()["request_id"] == response.headers["X-Request-ID"]


def test_error_request_id(client):
    response = client.get("/unknown")

    assert response.status_code == 404

    assert response.get_json()["request_id"] == response.headers["X-Request-ID"]


def test_allowed_cors_origin(client):
    response = client.get(
        ENDPOINT,
        headers={
            "Origin": "http://localhost:3000",
        },
    )

    assert response.headers["Access-Control-Allow-Origin"] == "http://localhost:3000"


def test_untrusted_cors_origin(client):
    response = client.get(
        ENDPOINT,
        headers={
            "Origin": "https://untrusted.example",
        },
    )

    assert "Access-Control-Allow-Origin" not in response.headers


def test_cors_preflight(client):
    response = client.options(
        ENDPOINT,
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": ("Authorization"),
        },
    )

    assert response.status_code == 200

    assert "GET" in response.headers["Access-Control-Allow-Methods"]

    assert "authorization" in response.headers["Access-Control-Allow-Headers"].lower()
