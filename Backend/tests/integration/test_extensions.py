"""Integration tests for Flask extensions."""

import pytest
from flask_jwt_extended import (
    create_access_token,
    decode_token,
)
from sqlalchemy import text

from app import create_app
from app.extensions import db, jwt, metadata

pytestmark = pytest.mark.integration


def test_database_initialized(app):
    assert app.config["DATABASE_ENABLED"] is True

    assert app.extensions["sqlalchemy"] is db


def test_database_deferred(development_app):
    assert development_app.config["DATABASE_ENABLED"] is False

    assert "sqlalchemy" not in development_app.extensions


def test_database_query(app):
    with app.app_context():
        result = db.session.execute(text("SELECT 1")).scalar_one()

        assert result == 1


def test_database_engine_isolation(app):
    second_app = create_app(
        environment="testing",
        config_overrides={
            "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
        },
    )

    with app.app_context():
        first_engine = db.engine

    with second_app.app_context():
        assert db.engine is not first_engine
        db.engine.dispose()


def test_migration_extension(app):
    assert "migrate" in app.extensions


def test_jwt_extension(app):
    assert app.extensions["flask-jwt-extended"] is jwt


def test_jwt_token_generation(app):
    with app.app_context():
        token = create_access_token(identity="test-user")

        payload = decode_token(token)

        assert payload["sub"] == "test-user"


def test_marshmallow_extension(app):
    assert "flask-marshmallow" in app.extensions


def test_limiter_extension(app):
    assert "limiter" in app.extensions


def test_database_metadata():
    assert db.metadata is metadata
    assert "pk" in metadata.naming_convention
    assert "fk" in metadata.naming_convention
