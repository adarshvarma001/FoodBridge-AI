"""Verify FoodBridge AI environment configuration."""

import os
import subprocess
import sys
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

BACKEND_DIR = Path(__file__).resolve().parents[1]

sys.path.insert(0, str(BACKEND_DIR))

from app import create_app
from app.config import get_bool, get_int, get_list


def raises_value_error(function) -> bool:
    """Check whether a function rejects invalid input."""

    try:
        function()
    except ValueError:
        return True

    return False


def main() -> None:
    """Execute environment configuration checks."""

    development_app = create_app(environment="development")

    testing_app = create_app(environment="testing")

    config = development_app.config

    overridden_app = create_app(
        {"APP_VERSION": "test-version"},
        environment="development",
    )

    git_check = subprocess.run(
        ["git", "check-ignore", "-q", ".env"],
        cwd=BACKEND_DIR,
        capture_output=True,
        check=False,
    )

    checks = {
        "environment_file_exists": (BACKEND_DIR / ".env").is_file(),
        "environment_template_exists": (BACKEND_DIR / ".env.example").is_file(),
        "development_environment": config["APP_ENV"] == "development",
        "application_name": config["APP_NAME"] == "FoodBridge AI",
        "application_version": config["APP_VERSION"] == "1.0.0",
        "api_version": config["API_VERSION"] == "v1",
        "server_host": config["APP_HOST"] == "127.0.0.1",
        "server_port": config["APP_PORT"] == 5000,
        "development_debug_disabled": development_app.debug is False,
        "development_testing_disabled": development_app.testing is False,
        "flask_secret_configured": len(config.get("SECRET_KEY") or "") >= 32,
        "jwt_secret_configured": len(config.get("JWT_SECRET_KEY") or "") >= 32,
        "independent_security_secrets": config["SECRET_KEY"]
        != config["JWT_SECRET_KEY"],
        "access_token_expiry": config["JWT_ACCESS_TOKEN_EXPIRES"]
        == timedelta(minutes=30),
        "refresh_token_expiry": config["JWT_REFRESH_TOKEN_EXPIRES"]
        == timedelta(days=7),
        "jwt_header_configuration": config["JWT_TOKEN_LOCATION"] == ["headers"],
        "cors_origins_configured": "http://localhost:3000" in config["CORS_ORIGINS"],
        "request_size_limit": config["MAX_CONTENT_LENGTH"] == 10 * 1024 * 1024,
        "database_tracking_disabled": config["SQLALCHEMY_TRACK_MODIFICATIONS"] is False,
        "testing_environment": testing_app.config["APP_ENV"] == "testing",
        "testing_mode_enabled": testing_app.testing is True,
        "testing_database_isolated": testing_app.config["SQLALCHEMY_DATABASE_URI"]
        == "sqlite:///:memory:",
        "testing_secret_isolated": testing_app.config["SECRET_KEY"]
        != config["SECRET_KEY"],
        "configuration_override_supported": overridden_app.config["APP_VERSION"]
        == "test-version",
        "configuration_isolation": config["APP_VERSION"] == "1.0.0",
        "invalid_environment_rejected": raises_value_error(
            lambda: create_app(environment="invalid")
        ),
        "missing_secret_rejected": raises_value_error(
            lambda: create_app(
                {"SECRET_KEY": ""},
                environment="development",
            )
        ),
        "environment_override_rejected": raises_value_error(
            lambda: create_app(
                {"APP_ENV": "testing"},
                environment="development",
            )
        ),
        "production_debug_rejected": raises_value_error(
            lambda: create_app(
                {"DEBUG": True},
                environment="production",
            )
        ),
        "production_missing_database_rejected": raises_value_error(
            lambda: create_app(
                {
                    "SQLALCHEMY_DATABASE_URI": None,
                    "DEBUG": False,
                },
                environment="production",
            )
        ),
        "environment_file_git_ignored": git_check.returncode == 0,
    }

    with patch.dict(
        os.environ,
        {
            "VERIFY_BOOL": "true",
            "VERIFY_INT": "25",
            "VERIFY_LIST": "a, b, c",
        },
    ):
        checks["boolean_parser"] = get_bool("VERIFY_BOOL") is True

        checks["integer_parser"] = get_int("VERIFY_INT", 10) == 25

        checks["list_parser"] = get_list("VERIFY_LIST") == ["a", "b", "c"]

    with patch.dict(
        os.environ,
        {
            "VERIFY_BOOL": "invalid",
            "VERIFY_INT": "-5",
        },
    ):
        checks["invalid_boolean_rejected"] = raises_value_error(
            lambda: get_bool("VERIFY_BOOL")
        )

        checks["invalid_integer_rejected"] = raises_value_error(
            lambda: get_int("VERIFY_INT", 10)
        )

    print("=" * 65)
    print("FOODBRIDGE AI - CONFIGURATION VERIFICATION")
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
        print("STATUS: CONFIGURATION_READY")
    else:
        print("STATUS: VERIFICATION_FAILED")

    print("=" * 65)

    sys.exit(0 if failed_count == 0 else 1)


if __name__ == "__main__":
    main()
