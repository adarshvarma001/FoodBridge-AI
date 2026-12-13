"""Custom application exceptions for FoodBridge AI."""

from typing import Any


class AppError(Exception):
    """Base exception for application-level errors."""

    status_code = 400
    error_code = "APPLICATION_ERROR"
    default_message = "An application error occurred."

    def __init__(
        self,
        message: str | None = None,
        details: Any = None,
    ) -> None:
        self.message = message or self.default_message
        self.details = details

        super().__init__(self.message)


class BadRequestError(AppError):
    """Invalid client request."""

    status_code = 400
    error_code = "BAD_REQUEST"
    default_message = "Invalid request."


class UnauthorizedError(AppError):
    """Authentication is required."""

    status_code = 401
    error_code = "UNAUTHORIZED"
    default_message = "Authentication is required."


class ForbiddenError(AppError):
    """Insufficient access permissions."""

    status_code = 403
    error_code = "FORBIDDEN"
    default_message = "Access denied."


class NotFoundError(AppError):
    """Requested resource does not exist."""

    status_code = 404
    error_code = "NOT_FOUND"
    default_message = "Requested resource was not found."


class ConflictError(AppError):
    """Resource or operation conflict."""

    status_code = 409
    error_code = "CONFLICT"
    default_message = "Resource conflict occurred."


class ValidationError(AppError):
    """Request data failed validation."""

    status_code = 422
    error_code = "VALIDATION_ERROR"
    default_message = "Request validation failed."


class ServiceUnavailableError(AppError):
    """Required service is unavailable."""

    status_code = 503
    error_code = "SERVICE_UNAVAILABLE"
    default_message = "Service is temporarily unavailable."
