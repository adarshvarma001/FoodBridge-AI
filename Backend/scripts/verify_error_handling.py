"""Verify centralized error handling and logging."""

import json
import logging
import sys
from datetime import timedelta
from pathlib import Path
from uuid import UUID

from flask_jwt_extended import create_access_token, jwt_required
from marshmallow import Schema, fields

BACKEND_DIR = Path(__file__).resolve().parents[1]

sys.path.insert(0, str(BACKEND_DIR))

from app import create_app
from app.core.exceptions import (
    BadRequestError,
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ServiceUnavailableError,
    UnauthorizedError,
    ValidationError,
)
from app.core.logging import JsonFormatter
from app.extensions import limiter


def main() -> None:
    """Execute error-handling verification checks."""

    app = create_app(environment="testing")

    prefix = "/api/v1/error-verification"

    exception_types = {
        "bad-request": BadRequestError,
        "unauthorized": UnauthorizedError,
        "forbidden": ForbiddenError,
        "not-found": NotFoundError,
        "conflict": ConflictError,
        "validation": ValidationError,
        "unavailable": ServiceUnavailableError,
    }

    @app.get(f"{prefix}/custom/<name>")
    def custom_error(name):
        raise exception_types[name]()

    @app.get(f"{prefix}/unexpected")
    def unexpected_error():
        raise RuntimeError("PRIVATE_INTERNAL_ERROR_DETAILS")

    @app.get(f"{prefix}/schema")
    def schema_error():
        class TestSchema(Schema):
            name = fields.String(required=True)

        return TestSchema().load({})

    @app.get(f"{prefix}/protected")
    @jwt_required()
    def protected():
        return {"status": "ok"}

    @app.get(f"{prefix}/limited")
    @limiter.limit("1 per minute")
    def limited():
        return {"status": "ok"}

    checks = {}

    with app.test_client() as client:
        # Verify all custom application exceptions.
        for name, exception_type in exception_types.items():
            response = client.get(f"{prefix}/custom/{name}")

            payload = response.get_json()

            checks[f"custom_{name}_status"] = (
                response.status_code == exception_type.status_code
            )

            checks[f"custom_{name}_error_code"] = (
                payload["error"]["code"] == exception_type.error_code
            )

        # Verify standard HTTP errors.
        response = client.get("/unknown-endpoint")
        payload = response.get_json()

        checks["http_404_status"] = response.status_code == 404

        checks["http_404_json"] = response.is_json

        checks["http_404_error_code"] = payload["error"]["code"] == "NOT_FOUND"

        response = client.post("/api/v1/health")

        checks["http_405_status"] = response.status_code == 405

        checks["http_405_error_code"] = (
            response.get_json()["error"]["code"] == "METHOD_NOT_ALLOWED"
        )

        checks["http_405_allow_header_preserved"] = "GET" in response.headers.get(
            "Allow", ""
        )

        # Verify unexpected exception handling.
        response = client.get(f"{prefix}/unexpected")
        payload = response.get_json()

        checks["internal_error_status"] = response.status_code == 500

        checks["internal_error_code"] = (
            payload["error"]["code"] == "INTERNAL_SERVER_ERROR"
        )

        checks["internal_error_details_hidden"] = (
            "PRIVATE_INTERNAL_ERROR_DETAILS" not in response.get_data(as_text=True)
        )

        # Verify Marshmallow validation errors.
        response = client.get(f"{prefix}/schema")

        checks["schema_validation_status"] = response.status_code == 422

        checks["schema_validation_details"] = (
            "name" in response.get_json()["error"]["details"]
        )

        # Verify request tracing.
        first = client.get("/api/v1/health/live")
        second = client.get("/api/v1/health/live")

        first_id = first.headers["X-Request-ID"]
        second_id = second.headers["X-Request-ID"]

        checks["request_id_header_available"] = bool(first_id)

        checks["request_id_valid_uuid"] = str(UUID(first_id)) == first_id

        checks["request_id_unique"] = first_id != second_id

        checks["request_id_body_matches_header"] = (
            first.get_json()["request_id"] == first_id
        )

        checks["error_request_id_available"] = (
            response.get_json()["request_id"] == response.headers["X-Request-ID"]
        )

        # Verify missing JWT.
        response = client.get(f"{prefix}/protected")

        checks["missing_jwt_status"] = response.status_code == 401

        checks["missing_jwt_error_code"] = (
            response.get_json()["error"]["code"] == "TOKEN_REQUIRED"
        )

        # Verify invalid JWT.
        response = client.get(
            f"{prefix}/protected",
            headers={
                "Authorization": "Bearer invalid-token",
            },
        )

        checks["invalid_jwt_status"] = response.status_code == 401

        checks["invalid_jwt_error_code"] = (
            response.get_json()["error"]["code"] == "INVALID_TOKEN"
        )

        # Verify expired and valid JWTs.
        with app.app_context():
            expired_token = create_access_token(
                identity="verification-user",
                expires_delta=timedelta(seconds=-60),
            )

            valid_token = create_access_token(
                identity="verification-user",
            )

        response = client.get(
            f"{prefix}/protected",
            headers={
                "Authorization": f"Bearer {expired_token}",
            },
        )

        checks["expired_jwt_status"] = response.status_code == 401

        checks["expired_jwt_error_code"] = (
            response.get_json()["error"]["code"] == "TOKEN_EXPIRED"
        )

        response = client.get(
            f"{prefix}/protected",
            headers={
                "Authorization": f"Bearer {valid_token}",
            },
        )

        checks["valid_jwt_accepted"] = response.status_code == 200

        # Verify standardized rate-limit errors.
        first = client.get(f"{prefix}/limited")
        second = client.get(f"{prefix}/limited")

        checks["rate_limit_first_request_accepted"] = first.status_code == 200

        checks["rate_limit_status"] = second.status_code == 429

        checks["rate_limit_error_code"] = (
            second.get_json()["error"]["code"] == "RATE_LIMIT_EXCEEDED"
        )

    # Verify structured JSON logging.
    formatter = JsonFormatter()

    record = logging.LogRecord(
        name="foodbridge.verification",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="Verification event",
        args=(),
        exc_info=None,
    )

    record.event = "verification"
    record.duration_ms = 10.5

    payload = json.loads(formatter.format(record))

    checks["structured_log_valid_json"] = isinstance(
        payload,
        dict,
    )

    checks["structured_log_timestamp"] = bool(payload["timestamp"])

    checks["structured_log_level"] = payload["level"] == "INFO"

    checks["structured_log_message"] = payload["message"] == "Verification event"

    checks["structured_log_event"] = payload["event"] == "verification"

    checks["structured_log_duration"] = payload["duration_ms"] == 10.5

    checks["logging_handler_configured"] = any(
        isinstance(handler.formatter, JsonFormatter) for handler in app.logger.handlers
    )

    print("=" * 65)
    print("FOODBRIDGE AI - ERROR HANDLING VERIFICATION")
    print("=" * 65)

    for name, passed in checks.items():
        status = "PASS" if passed else "FAIL"
        print(f"[{status}] {name}")

    passed_count = sum(checks.values())
    failed_count = len(checks) - passed_count

    print("=" * 65)
    print(f"Total checks : {len(checks)}")
    print(f"Passed       : {passed_count}")
    print(f"Failed       : {failed_count}")

    if failed_count == 0:
        print("STATUS: ERROR_HANDLING_READY")
    else:
        print("STATUS: VERIFICATION_FAILED")

    print("=" * 65)

    sys.exit(0 if failed_count == 0 else 1)


if __name__ == "__main__":
    main()
