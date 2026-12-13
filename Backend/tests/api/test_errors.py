"""API tests for centralized error handling."""

from datetime import timedelta

import pytest
from flask_jwt_extended import (
    create_access_token,
    jwt_required,
)
from marshmallow import Schema, fields

from app.core.exceptions import (
    BadRequestError,
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ServiceUnavailableError,
    UnauthorizedError,
    ValidationError,
)
from app.extensions import limiter

pytestmark = pytest.mark.api


@pytest.fixture
def error_client(app):
    """Register isolated test-only endpoints."""

    @app.get("/api/v1/test/error/<name>")
    def custom_error(name):
        exceptions = {
            "bad": BadRequestError,
            "unauthorized": UnauthorizedError,
            "forbidden": ForbiddenError,
            "missing": NotFoundError,
            "conflict": ConflictError,
            "validation": ValidationError,
            "unavailable": ServiceUnavailableError,
        }

        raise exceptions[name]()

    @app.get("/api/v1/test/unexpected")
    def unexpected():
        raise RuntimeError("PRIVATE_ERROR_DETAILS")

    @app.get("/api/v1/test/schema")
    def schema_error():
        class TestSchema(Schema):
            name = fields.String(required=True)

        return TestSchema().load({})

    @app.get("/api/v1/test/protected")
    @jwt_required()
    def protected():
        return {"status": "ok"}

    @app.get("/api/v1/test/limited")
    @limiter.limit("1 per minute")
    def limited():
        return {"status": "ok"}

    return app.test_client()


@pytest.mark.parametrize(
    ("name", "status", "code"),
    [
        ("bad", 400, "BAD_REQUEST"),
        ("unauthorized", 401, "UNAUTHORIZED"),
        ("forbidden", 403, "FORBIDDEN"),
        ("missing", 404, "NOT_FOUND"),
        ("conflict", 409, "CONFLICT"),
        ("validation", 422, "VALIDATION_ERROR"),
        ("unavailable", 503, "SERVICE_UNAVAILABLE"),
    ],
)
def test_custom_errors(
    error_client,
    name,
    status,
    code,
):
    response = error_client.get(f"/api/v1/test/error/{name}")

    assert response.status_code == status
    assert response.get_json()["error"]["code"] == code


def test_unknown_endpoint(client):
    response = client.get("/unknown")

    assert response.status_code == 404
    assert response.is_json
    assert response.get_json()["error"]["code"] == ("NOT_FOUND")


def test_method_not_allowed(client):
    response = client.post("/api/v1/health")

    assert response.status_code == 405
    assert "GET" in response.headers["Allow"]


def test_unexpected_error(error_client):
    response = error_client.get("/api/v1/test/unexpected")

    assert response.status_code == 500

    assert response.get_json()["error"]["code"] == "INTERNAL_SERVER_ERROR"

    assert "PRIVATE_ERROR_DETAILS" not in response.get_data(as_text=True)


def test_schema_validation(error_client):
    response = error_client.get("/api/v1/test/schema")

    assert response.status_code == 422

    assert "name" in response.get_json()["error"]["details"]


def test_missing_token(error_client):
    response = error_client.get("/api/v1/test/protected")

    assert response.status_code == 401

    assert response.get_json()["error"]["code"] == "TOKEN_REQUIRED"


def test_invalid_token(error_client):
    response = error_client.get(
        "/api/v1/test/protected",
        headers={
            "Authorization": "Bearer invalid-token",
        },
    )

    assert response.status_code == 401

    assert response.get_json()["error"]["code"] == "INVALID_TOKEN"


def test_expired_token(app, error_client):
    with app.app_context():
        token = create_access_token(
            identity="test-user",
            expires_delta=timedelta(seconds=-60),
        )

    response = error_client.get(
        "/api/v1/test/protected",
        headers={
            "Authorization": f"Bearer {token}",
        },
    )

    assert response.status_code == 401

    assert response.get_json()["error"]["code"] == "TOKEN_EXPIRED"


def test_valid_token(app, error_client):
    with app.app_context():
        token = create_access_token(identity="test-user")

    response = error_client.get(
        "/api/v1/test/protected",
        headers={
            "Authorization": f"Bearer {token}",
        },
    )

    assert response.status_code == 200


def test_rate_limit(error_client):
    endpoint = "/api/v1/test/limited"

    first = error_client.get(endpoint)
    second = error_client.get(endpoint)

    assert first.status_code == 200
    assert second.status_code == 429

    assert second.get_json()["error"]["code"] == "RATE_LIMIT_EXCEEDED"
