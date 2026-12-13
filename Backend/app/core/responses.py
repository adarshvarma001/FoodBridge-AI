"""Standardized API responses for FoodBridge AI."""

from datetime import UTC, datetime
from typing import Any

from flask import Response, g, has_request_context, jsonify


def utc_timestamp() -> str:
    """Return the current UTC timestamp."""

    return datetime.now(UTC).isoformat()


def get_request_id() -> str | None:
    """Return the current request identifier."""

    if not has_request_context():
        return None

    return getattr(g, "request_id", None)


def success_response(
    message: str,
    data: Any = None,
    status_code: int = 200,
) -> tuple[Response, int]:
    """Build a standardized successful API response."""

    return jsonify(
        {
            "success": True,
            "message": message,
            "data": data,
            "timestamp": utc_timestamp(),
            "request_id": get_request_id(),
        }
    ), status_code


def error_response(
    message: str,
    error_code: str,
    status_code: int = 400,
    details: Any = None,
) -> tuple[Response, int]:
    """Build a standardized unsuccessful API response."""

    return jsonify(
        {
            "success": False,
            "message": message,
            "error": {
                "code": error_code,
                "details": details,
            },
            "timestamp": utc_timestamp(),
            "request_id": get_request_id(),
        }
    ), status_code
