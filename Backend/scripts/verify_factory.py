"""Verify the FoodBridge AI application factory."""

import sys
from pathlib import Path

from flask import Flask

BACKEND_DIR = Path(__file__).resolve().parents[1]

sys.path.insert(0, str(BACKEND_DIR))

from app import create_app


def main() -> None:
    """Execute application factory verification checks."""

    app = create_app()

    second_app = create_app()

    testing_app = create_app(
        {
            "TESTING": True,
            "APP_VERSION": "test-version",
        }
    )

    with app.app_context():
        from flask import current_app

        context_valid = current_app.config["APP_NAME"] == "FoodBridge AI"

    with app.test_client() as client:
        response = client.get("/")

    import run
    import wsgi

    checks = {
        "factory_is_callable": callable(create_app),
        "valid_flask_instance": isinstance(app, Flask),
        "correct_application_name": app.config["APP_NAME"] == "FoodBridge AI",
        "correct_application_version": app.config["APP_VERSION"] == "1.0.0",
        "correct_api_version": app.config["API_VERSION"] == "v1",
        "debug_disabled_by_default": app.debug is False,
        "testing_disabled_by_default": app.testing is False,
        "independent_application_instances": app is not second_app,
        "configuration_override_supported": testing_app.testing is True,
        "configuration_override_applied": testing_app.config["APP_VERSION"]
        == "test-version",
        "configuration_isolation": app.config["APP_VERSION"] == "1.0.0"
        and app.testing is False,
        "application_context_available": context_valid,
        "http_request_handling": response.status_code == 404,
        "development_entrypoint_available": callable(run.main),
        "wsgi_entrypoint_available": isinstance(wsgi.app, Flask),
    }

    print("=" * 65)
    print("FOODBRIDGE AI - APPLICATION FACTORY VERIFICATION")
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
        print("STATUS: APPLICATION_FACTORY_READY")
    else:
        print("STATUS: VERIFICATION_FAILED")

    print("=" * 65)

    sys.exit(0 if failed_count == 0 else 1)


if __name__ == "__main__":
    main()
