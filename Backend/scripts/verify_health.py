"""Verify FoodBridge AI health monitoring APIs."""

import sys
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from sqlalchemy.exc import OperationalError

BACKEND_DIR = Path(__file__).resolve().parents[1]

sys.path.insert(0, str(BACKEND_DIR))

from app import create_app
from app.extensions import db


def main() -> None:
    """Execute health API verification checks."""

    development_app = create_app(
        environment="development",
        config_overrides={"SQLALCHEMY_DATABASE_URI": None},
    )

    testing_app = create_app(environment="testing")

    prefix = "/api/v1/health"

    with development_app.test_client() as client:
        health_response = client.get(prefix)
        live_response = client.get(f"{prefix}/live")
        ready_response = client.get(f"{prefix}/ready")
        version_response = client.get(f"{prefix}/version")

        health = health_response.get_json()
        live = live_response.get_json()
        ready = ready_response.get_json()
        version = version_response.get_json()

        checks = {
            "health_endpoint_available": health_response.status_code == 200,
            "health_json_response": health_response.is_json,
            "health_success_flag": health["success"] is True,
            "development_health_degraded": health["data"]["status"] == "DEGRADED",
            "development_not_ready": health["data"]["ready"] is False,
            "application_component_up": health["data"]["components"]["application"][
                "status"
            ]
            == "UP",
            "database_not_configured": health["data"]["components"]["database"][
                "status"
            ]
            == "NOT_CONFIGURED",
            "liveness_endpoint_available": live_response.status_code == 200,
            "liveness_status_up": live["data"]["status"] == "UP",
            "readiness_returns_503": ready_response.status_code == 503,
            "readiness_failure_flag": ready["success"] is False,
            "readiness_error_code": ready["error"]["code"] == "SERVICE_NOT_READY",
            "version_endpoint_available": version_response.status_code == 200,
            "correct_application_name": version["data"]["application"]
            == "FoodBridge AI",
            "correct_application_version": version["data"]["application_version"]
            == "1.0.0",
            "correct_api_version": version["data"]["api_version"] == "v1",
            "utc_timestamp_available": datetime.fromisoformat(health["timestamp"])
            .utcoffset()
            .total_seconds()
            == 0,
            "unsupported_method_rejected": client.post(prefix).status_code == 405,
            "unknown_route_rejected": client.get("/unknown").status_code == 404,
            "cors_header_available": client.get(
                prefix,
                headers={"Origin": "http://localhost:3000"},
            ).headers.get("Access-Control-Allow-Origin")
            == "http://localhost:3000",
        }

    with testing_app.test_client() as client:
        health_response = client.get(prefix)
        ready_response = client.get(f"{prefix}/ready")

        health = health_response.get_json()
        ready = ready_response.get_json()

        database = health["data"]["components"]["database"]

        checks.update(
            {
                "testing_health_available": health_response.status_code == 200,
                "testing_health_up": health["data"]["status"] == "UP",
                "testing_database_up": database["status"] == "UP",
                "testing_database_available": database["available"] is True,
                "database_response_time_available": database["response_time_ms"] >= 0,
                "testing_readiness_available": ready_response.status_code == 200,
                "testing_readiness_success": ready["success"] is True,
                "testing_service_ready": ready["data"]["ready"] is True,
            }
        )

    # Simulate database failure without modifying
    # the actual database configuration.
    with testing_app.app_context():
        engine = db.engine

        with (
            patch.object(
                engine,
                "connect",
                side_effect=OperationalError(
                    "SELECT 1",
                    {},
                    Exception("Simulated database failure"),
                ),
            ),
            testing_app.test_client() as client,
        ):
            health_response = client.get(prefix)
            ready_response = client.get(f"{prefix}/ready")
            live_response = client.get(f"{prefix}/live")

            health = health_response.get_json()
            ready = ready_response.get_json()

            checks.update(
                {
                    "database_failure_detected": health["data"]["components"][
                        "database"
                    ]["status"]
                    == "DOWN",
                    "database_failure_degrades_health": health["data"]["status"]
                    == "DEGRADED",
                    "database_failure_readiness_503": ready_response.status_code == 503,
                    "liveness_independent_of_database": live_response.status_code
                    == 200,
                    "database_error_not_exposed": "Simulated database failure"
                    not in ready_response.get_data(as_text=True),
                    "database_failure_error_code": ready["error"]["code"]
                    == "SERVICE_NOT_READY",
                }
            )

    # Verify recovery after the simulated failure.
    with testing_app.test_client() as client:
        response = client.get(f"{prefix}/ready")

        checks["readiness_recovers_after_failure"] = response.status_code == 200

    print("=" * 65)
    print("FOODBRIDGE AI - HEALTH API VERIFICATION")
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
        print("STATUS: HEALTH_APIS_READY")
    else:
        print("STATUS: VERIFICATION_FAILED")

    print("=" * 65)

    sys.exit(0 if failed_count == 0 else 1)


if __name__ == "__main__":
    main()
