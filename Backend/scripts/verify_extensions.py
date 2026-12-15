"""Verify FoodBridge AI extensions and Blueprints."""

import sys
from pathlib import Path

from flask import Blueprint, Flask
from flask_jwt_extended import (
    create_access_token,
    decode_token,
)
from marshmallow import Schema, fields
from sqlalchemy import text

BACKEND_DIR = Path(__file__).resolve().parents[1]

sys.path.insert(0, str(BACKEND_DIR))

from app import create_app
from app.extensions import (
    cors,
    db,
    jwt,
    limiter,
    ma,
    metadata,
    migrate,
)
from app.modules.health import health_bp


def main() -> None:
    """Execute extension verification checks."""

    development_app = create_app(
        environment="development",
        config_overrides={"SQLALCHEMY_DATABASE_URI": None},
    )

    testing_app = create_app(environment="testing")

    second_testing_app = create_app(environment="testing")

    checks = {
        "valid_development_application": isinstance(development_app, Flask),
        "valid_testing_application": isinstance(testing_app, Flask),
        "development_database_deferred": development_app.config["DATABASE_ENABLED"]
        is False,
        "development_sqlalchemy_not_initialized": "sqlalchemy"
        not in development_app.extensions,
        "testing_database_enabled": testing_app.config["DATABASE_ENABLED"] is True,
        "sqlalchemy_initialized": testing_app.extensions.get("sqlalchemy") is db,
        "migrate_initialized": "migrate" in testing_app.extensions,
        "jwt_initialized": testing_app.extensions.get("flask-jwt-extended") is jwt,
        "marshmallow_initialized": "flask-marshmallow" in testing_app.extensions,
        "rate_limiter_initialized": "limiter" in testing_app.extensions,
        "database_metadata_configured": db.metadata is metadata,
        "constraint_naming_configured": "pk" in metadata.naming_convention
        and "fk" in metadata.naming_convention,
        "health_blueprint_valid": isinstance(health_bp, Blueprint),
        "health_blueprint_registered": development_app.blueprints.get("health")
        is health_bp,
        "testing_blueprint_registered": testing_app.blueprints.get("health")
        is health_bp,
        "independent_application_instances": testing_app is not second_testing_app,
        "cors_configuration_available": bool(testing_app.config["CORS_ORIGINS"]),
        "extension_instances_available": all(
            extension is not None
            for extension in (
                db,
                migrate,
                jwt,
                ma,
                cors,
                limiter,
            )
        ),
    }

    with testing_app.app_context():
        result = db.session.execute(text("SELECT 1")).scalar_one()

        checks["database_query_successful"] = result == 1

        checks["testing_database_dialect"] = db.engine.dialect.name == "sqlite"

        first_engine = db.engine

        token = create_access_token(identity="verification-user")

        decoded = decode_token(token)

        checks["jwt_token_generation"] = isinstance(token, str) and bool(token)

        checks["jwt_token_decoding"] = decoded["sub"] == "verification-user"

    with second_testing_app.app_context():
        checks["database_engine_isolation"] = db.engine is not first_engine

    class VerificationSchema(Schema):
        name = fields.String(required=True)

    schema = VerificationSchema()

    checks["schema_validation"] = schema.load({"name": "FoodBridge AI"}) == {
        "name": "FoodBridge AI"
    }

    # Temporary test-only endpoint.
    @testing_app.get("/api/v1/extension-verification")
    @limiter.limit("2 per minute")
    def extension_verification():
        return {"status": "ok"}

    with testing_app.test_client() as client:
        allowed_response = client.get(
            "/api/v1/extension-verification",
            headers={"Origin": "http://localhost:3000"},
        )

        blocked_origin_response = client.get(
            "/api/v1/extension-verification",
            headers={"Origin": "https://untrusted.example"},
        )

        limited_response = client.get("/api/v1/extension-verification")

        checks["cors_allowed_origin"] = (
            allowed_response.headers.get("Access-Control-Allow-Origin")
            == "http://localhost:3000"
        )

        checks["cors_untrusted_origin_rejected"] = (
            "Access-Control-Allow-Origin" not in blocked_origin_response.headers
        )

        checks["rate_limiting_enforced"] = (
            allowed_response.status_code == 200
            and blocked_origin_response.status_code == 200
            and limited_response.status_code == 429
        )

        checks["unregistered_route_returns_404"] = client.get("/").status_code == 404

    print("=" * 65)
    print("FOODBRIDGE AI - EXTENSION VERIFICATION")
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
        print("STATUS: EXTENSIONS_READY")
    else:
        print("STATUS: VERIFICATION_FAILED")

    print("=" * 65)

    sys.exit(0 if failed_count == 0 else 1)


if __name__ == "__main__":
    main()
