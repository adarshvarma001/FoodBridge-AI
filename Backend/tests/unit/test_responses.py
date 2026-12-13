"""Unit tests for standardized API responses."""

from datetime import datetime

import pytest
from flask import g

from app.core.responses import (
    error_response,
    get_request_id,
    success_response,
    utc_timestamp,
)

pytestmark = pytest.mark.unit


def test_utc_timestamp():
    timestamp = datetime.fromisoformat(utc_timestamp())

    assert timestamp.utcoffset().total_seconds() == 0


def test_success_response(app):
    with app.test_request_context():
        response, status = success_response(
            message="Operation completed.",
            data={"value": 10},
        )

        payload = response.get_json()

        assert status == 200
        assert payload["success"] is True
        assert payload["data"] == {"value": 10}
        assert payload["timestamp"]


def test_custom_success_status(app):
    with app.test_request_context():
        _, status = success_response(
            message="Resource created.",
            status_code=201,
        )

        assert status == 201


def test_error_response(app):
    with app.test_request_context():
        response, status = error_response(
            message="Invalid request.",
            error_code="BAD_REQUEST",
            status_code=400,
            details={"field": "email"},
        )

        payload = response.get_json()

        assert status == 400
        assert payload["success"] is False
        assert payload["error"]["code"] == "BAD_REQUEST"
        assert payload["error"]["details"] == {
            "field": "email",
        }


def test_request_id_outside_request():
    assert get_request_id() is None


def test_request_id_inside_request(app):
    with app.test_request_context():
        g.request_id = "test-request-id"

        assert get_request_id() == "test-request-id"


def test_response_request_id(app):
    with app.test_request_context():
        g.request_id = "test-request-id"

        response, _ = success_response("Success.")

        assert response.get_json()["request_id"] == "test-request-id"
