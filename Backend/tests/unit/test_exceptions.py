"""Unit tests for custom application exceptions."""

import pytest

from app.core.exceptions import (
    AppError,
    BadRequestError,
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ServiceUnavailableError,
    UnauthorizedError,
    ValidationError,
)

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("exception_type", "status", "code"),
    [
        (BadRequestError, 400, "BAD_REQUEST"),
        (UnauthorizedError, 401, "UNAUTHORIZED"),
        (ForbiddenError, 403, "FORBIDDEN"),
        (NotFoundError, 404, "NOT_FOUND"),
        (ConflictError, 409, "CONFLICT"),
        (ValidationError, 422, "VALIDATION_ERROR"),
        (
            ServiceUnavailableError,
            503,
            "SERVICE_UNAVAILABLE",
        ),
    ],
)
def test_exception_contract(
    exception_type,
    status,
    code,
):
    error = exception_type()

    assert isinstance(error, AppError)
    assert error.status_code == status
    assert error.error_code == code
    assert error.message


def test_custom_exception_message():
    error = NotFoundError("Donation not found.")

    assert error.message == "Donation not found."
    assert str(error) == "Donation not found."


def test_exception_details():
    details = {
        "email": ["Invalid email address."],
    }

    error = ValidationError(details=details)

    assert error.details == details


def test_default_exception_details():
    error = BadRequestError()

    assert error.details is None
