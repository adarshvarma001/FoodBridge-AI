"""API tests for health and readiness endpoints."""

from unittest.mock import patch

import pytest
from sqlalchemy.exc import OperationalError

from app.extensions import db

pytestmark = pytest.mark.api

PREFIX = "/api/v1/health"


def test_health_endpoint(client):
    response = client.get(PREFIX)

    assert response.status_code == 200
    assert response.is_json
    assert response.get_json()["success"] is True


def test_liveness_endpoint(client):
    response = client.get(f"{PREFIX}/live")

    assert response.status_code == 200
    assert response.get_json()["data"]["status"] == "UP"


def test_readiness_endpoint(client):
    response = client.get(f"{PREFIX}/ready")

    assert response.status_code == 200
    assert response.get_json()["data"]["ready"] is True


def test_version_endpoint(client):
    response = client.get(f"{PREFIX}/version")

    payload = response.get_json()["data"]

    assert response.status_code == 200
    assert payload["application"] == "FoodBridge AI"
    assert payload["application_version"] == "1.0.0"
    assert payload["api_version"] == "v1"


def test_development_health(development_client):
    response = development_client.get(PREFIX)

    payload = response.get_json()["data"]

    assert response.status_code == 200
    assert payload["status"] == "DEGRADED"
    assert payload["ready"] is False


def test_development_readiness(development_client):
    response = development_client.get(f"{PREFIX}/ready")

    assert response.status_code == 503

    assert response.get_json()["error"]["code"] == "SERVICE_NOT_READY"


def test_development_liveness(development_client):
    response = development_client.get(f"{PREFIX}/live")

    assert response.status_code == 200


def test_database_not_configured(development_client):
    response = development_client.get(PREFIX)

    database = response.get_json()["data"]["components"]["database"]

    assert database["status"] == "NOT_CONFIGURED"
    assert database["available"] is False


def test_database_failure(app, client):
    with (
        app.app_context(),
        patch.object(
            db.engine,
            "connect",
            side_effect=OperationalError(
                "SELECT 1",
                {},
                Exception("Simulated failure"),
            ),
        ),
    ):
        response = client.get(f"{PREFIX}/ready")

        assert response.status_code == 503

        database = response.get_json()["error"]["details"]["components"]["database"]

        assert database["status"] == "DOWN"

        assert client.get(f"{PREFIX}/live").status_code == 200

    assert client.get(f"{PREFIX}/ready").status_code == 200


def test_health_unsupported_method(client):
    response = client.post(PREFIX)

    assert response.status_code == 405
    assert response.is_json
