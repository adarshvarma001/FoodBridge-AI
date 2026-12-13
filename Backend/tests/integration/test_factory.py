"""Integration tests for the application factory."""

import pytest
from flask import Flask

from app import create_app

pytestmark = pytest.mark.integration


def test_application_instance(app):
    assert isinstance(app, Flask)


def test_application_configuration(app):
    assert app.config["APP_NAME"] == "FoodBridge AI"
    assert app.config["APP_VERSION"] == "1.0.0"
    assert app.config["API_VERSION"] == "v1"


def test_testing_configuration(app):
    assert app.config["APP_ENV"] == "testing"
    assert app.config["TESTING"] is True
    assert app.config["DEBUG"] is False


def test_development_configuration(development_app):
    assert development_app.config["APP_ENV"] == "development"

    assert development_app.config["TESTING"] is False


def test_application_isolation(app):
    second_app = create_app(
        environment="testing",
        config_overrides={
            "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
            "APP_VERSION": "test-version",
        },
    )

    assert app is not second_app

    assert app.config["APP_VERSION"] == "1.0.0"

    assert second_app.config["APP_VERSION"] == "test-version"


def test_invalid_environment():
    with pytest.raises(ValueError):
        create_app(environment="invalid")


def test_environment_override_rejected():
    with pytest.raises(ValueError):
        create_app(
            environment="testing",
            config_overrides={
                "APP_ENV": "production",
            },
        )


def test_health_blueprint_registration(app):
    assert "health" in app.blueprints


def test_health_routes_registered(app):
    rules = {rule.rule for rule in app.url_map.iter_rules()}

    assert "/api/v1/health" in rules
    assert "/api/v1/health/live" in rules
    assert "/api/v1/health/ready" in rules
    assert "/api/v1/health/version" in rules
