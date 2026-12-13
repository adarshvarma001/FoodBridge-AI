"""Health monitoring services for FoodBridge AI."""

from time import perf_counter
from typing import Any

from flask import current_app
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.extensions import db


def check_application() -> dict[str, Any]:
    """Check application liveness."""

    return {
        "status": "UP",
        "name": current_app.config["APP_NAME"],
    }


def check_database() -> dict[str, Any]:
    """Check database configuration and connectivity."""

    if not current_app.config.get("DATABASE_ENABLED", False):
        return {
            "status": "NOT_CONFIGURED",
            "available": False,
        }

    start_time = perf_counter()

    try:
        with db.engine.connect() as connection:
            result = connection.execute(text("SELECT 1")).scalar_one()

        if result != 1:
            return {
                "status": "DOWN",
                "available": False,
            }

    except SQLAlchemyError:
        current_app.logger.warning("Database health check failed.")

        return {
            "status": "DOWN",
            "available": False,
        }

    response_time_ms = (perf_counter() - start_time) * 1000

    return {
        "status": "UP",
        "available": True,
        "response_time_ms": round(response_time_ms, 3),
    }


def get_version_information() -> dict[str, str]:
    """Return public application version information."""

    return {
        "application": current_app.config["APP_NAME"],
        "application_version": current_app.config["APP_VERSION"],
        "api_version": current_app.config["API_VERSION"],
    }


def get_health_status() -> dict[str, Any]:
    """Return application and dependency health."""

    application = check_application()
    database = check_database()

    ready = application["status"] == "UP" and database["available"]

    return {
        "status": "UP" if ready else "DEGRADED",
        "ready": ready,
        "components": {
            "application": application,
            "database": database,
        },
    }
