"""Centralized error handling for FoodBridge AI."""

from flask import Flask, Response
from marshmallow import ValidationError as SchemaValidationError
from werkzeug.exceptions import HTTPException

from app.core.exceptions import AppError
from app.core.responses import error_response
from app.extensions import jwt

HTTP_ERROR_CODES = {
    400: "BAD_REQUEST",
    401: "UNAUTHORIZED",
    403: "FORBIDDEN",
    404: "NOT_FOUND",
    405: "METHOD_NOT_ALLOWED",
    409: "CONFLICT",
    413: "PAYLOAD_TOO_LARGE",
    415: "UNSUPPORTED_MEDIA_TYPE",
    422: "VALIDATION_ERROR",
    429: "RATE_LIMIT_EXCEEDED",
    500: "INTERNAL_SERVER_ERROR",
    503: "SERVICE_UNAVAILABLE",
}


HTTP_ERROR_MESSAGES = {
    400: "Invalid request.",
    401: "Authentication is required.",
    403: "Access denied.",
    404: "Requested resource was not found.",
    405: "HTTP method is not allowed.",
    409: "Resource conflict occurred.",
    413: "Request payload is too large.",
    415: "Unsupported media type.",
    422: "Request validation failed.",
    429: "Too many requests.",
    500: "An internal server error occurred.",
    503: "Service is temporarily unavailable.",
}


def register_error_handlers(app: Flask) -> None:
    """Register centralized application error handlers."""

    @app.errorhandler(AppError)
    def handle_application_error(
        error: AppError,
    ) -> tuple[Response, int]:
        """Handle custom application exceptions."""

        return error_response(
            message=error.message,
            error_code=error.error_code,
            status_code=error.status_code,
            details=error.details,
        )

    @app.errorhandler(SchemaValidationError)
    def handle_schema_error(
        error: SchemaValidationError,
    ) -> tuple[Response, int]:
        """Handle Marshmallow validation failures."""

        return error_response(
            message="Request validation failed.",
            error_code="VALIDATION_ERROR",
            status_code=422,
            details=error.messages,
        )

    @app.errorhandler(HTTPException)
    def handle_http_error(
        error: HTTPException,
    ) -> Response:
        """Convert HTTP exceptions into JSON."""

        status_code = error.code or 500

        json_response, _ = error_response(
            message=HTTP_ERROR_MESSAGES.get(
                status_code,
                "HTTP request failed.",
            ),
            error_code=HTTP_ERROR_CODES.get(
                status_code,
                "HTTP_ERROR",
            ),
            status_code=status_code,
        )

        response = error.get_response()

        response.set_data(json_response.get_data())

        response.content_type = "application/json"

        return response

    @app.errorhandler(Exception)
    def handle_unexpected_error(
        error: Exception,
    ) -> tuple[Response, int]:
        """Handle unexpected internal exceptions."""

        app.logger.error(
            "Unhandled application exception.",
            exc_info=error,
            extra={
                "event": "unhandled_exception",
            },
        )

        return error_response(
            message="An internal server error occurred.",
            error_code="INTERNAL_SERVER_ERROR",
            status_code=500,
        )


def register_jwt_handlers() -> None:
    """Register standardized JWT error responses."""

    @jwt.unauthorized_loader
    def missing_token_callback(reason):
        return error_response(
            message="Authentication token is required.",
            error_code="TOKEN_REQUIRED",
            status_code=401,
        )

    @jwt.invalid_token_loader
    def invalid_token_callback(reason):
        return error_response(
            message="Authentication token is invalid.",
            error_code="INVALID_TOKEN",
            status_code=401,
        )

    @jwt.expired_token_loader
    def expired_token_callback(jwt_header, jwt_payload):
        return error_response(
            message="Authentication token has expired.",
            error_code="TOKEN_EXPIRED",
            status_code=401,
        )

    @jwt.revoked_token_loader
    def revoked_token_callback(jwt_header, jwt_payload):
        return error_response(
            message="Authentication token has been revoked.",
            error_code="TOKEN_REVOKED",
            status_code=401,
        )

    @jwt.needs_fresh_token_loader
    def fresh_token_callback(jwt_header, jwt_payload):
        return error_response(
            message="Fresh authentication is required.",
            error_code="FRESH_TOKEN_REQUIRED",
            status_code=401,
        )
