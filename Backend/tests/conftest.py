"""Shared fixtures for FoodBridge AI backend tests."""

from collections.abc import Iterator

import pytest
from flask import Flask
from flask.testing import FlaskClient

from app import create_app
from app.extensions import db


@pytest.fixture
def app() -> Iterator[Flask]:
    """Create an isolated testing application."""

    application = create_app(
        environment="testing",
        config_overrides={
            "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
            "RATELIMIT_STORAGE_URI": "memory://",
            "LOG_LEVEL": "WARNING",
            "CORS_ORIGINS": [
                "http://localhost:3000",
            ],
        },
    )

    yield application

    with application.app_context():
        db.session.remove()
        db.engine.dispose()


@pytest.fixture
def client(app: Flask) -> FlaskClient:
    """Create a Flask HTTP testing client."""

    return app.test_client()


@pytest.fixture
def development_app(monkeypatch) -> Flask:
    """Create a development app without a database."""

    monkeypatch.setenv("DATABASE_URL", "")

    return create_app(
        environment="development",
        config_overrides={
            "SQLALCHEMY_DATABASE_URI": None,
            "LOG_LEVEL": "WARNING",
            "CORS_ORIGINS": [
                "http://localhost:3000",
            ],
        },
    )


@pytest.fixture
def development_client(
    development_app: Flask,
) -> FlaskClient:
    """Create a development testing client."""

    return development_app.test_client()
