"""Health monitoring API endpoints."""

from flask import Blueprint, Response

from app.core.responses import (
    error_response,
    success_response,
)
from app.modules.health.services import (
    check_application,
    get_health_status,
    get_version_information,
)

health_bp = Blueprint(
    "health",
    __name__,
)


@health_bp.get("")
def health() -> tuple[Response, int]:
    """Return overall application health."""

    return success_response(
        message="Health status retrieved.",
        data=get_health_status(),
    )


@health_bp.get("/live")
def liveness() -> tuple[Response, int]:
    """Return application liveness status."""

    return success_response(
        message="Application is running.",
        data=check_application(),
    )


@health_bp.get("/ready")
def readiness() -> tuple[Response, int]:
    """Return application readiness status."""

    health_status = get_health_status()

    if not health_status["ready"]:
        return error_response(
            message="Service is not ready.",
            error_code="SERVICE_NOT_READY",
            status_code=503,
            details=health_status,
        )

    return success_response(
        message="Service is ready.",
        data=health_status,
    )


@health_bp.get("/version")
def version() -> tuple[Response, int]:
    """Return application version information."""

    return success_response(
        message="Version information retrieved.",
        data=get_version_information(),
    )
