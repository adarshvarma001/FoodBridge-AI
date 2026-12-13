"""Unit tests for structured JSON logging."""

import json
import logging
import sys

import pytest
from flask import g

from app.core.logging import JsonFormatter

pytestmark = pytest.mark.unit


def create_log_record():
    return logging.LogRecord(
        name="foodbridge.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="Testing structured logging.",
        args=(),
        exc_info=None,
    )


def test_json_log_format():
    formatter = JsonFormatter()

    payload = json.loads(formatter.format(create_log_record()))

    assert payload["level"] == "INFO"
    assert payload["logger"] == "foodbridge.test"
    assert payload["timestamp"]
    assert payload["message"] == ("Testing structured logging.")


def test_log_extra_fields():
    record = create_log_record()

    record.event = "http_request"
    record.method = "GET"
    record.status_code = 200
    record.duration_ms = 1.5

    payload = json.loads(JsonFormatter().format(record))

    assert payload["event"] == "http_request"
    assert payload["method"] == "GET"
    assert payload["status_code"] == 200
    assert payload["duration_ms"] == 1.5


def test_log_request_id(app):
    with app.test_request_context():
        g.request_id = "verification-request"

        payload = json.loads(JsonFormatter().format(create_log_record()))

        assert payload["request_id"] == "verification-request"


def test_exception_type_logging():
    record = create_log_record()

    try:
        raise RuntimeError("Private error details.")
    except RuntimeError:
        record.exc_info = sys.exc_info()

    payload = json.loads(JsonFormatter().format(record))

    assert payload["exception_type"] == "RuntimeError"
    assert "Private error details." not in str(payload)
