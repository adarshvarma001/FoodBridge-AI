"""Centralized Flask extensions for FoodBridge AI."""

from flask import Flask
from flask_cors import CORS
from flask_jwt_extended import JWTManager
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_marshmallow import Marshmallow
from flask_migrate import Migrate
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import MetaData

# Consistent database constraint naming
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


metadata = MetaData(naming_convention=NAMING_CONVENTION)


# Independent extension instances
db = SQLAlchemy(metadata=metadata)

migrate = Migrate()

jwt = JWTManager()

ma = Marshmallow()

cors = CORS()

limiter = Limiter(
    key_func=get_remote_address,
    default_limits=[],
)


def init_extensions(app: Flask) -> None:
    """Initialize extensions for a Flask application."""

    database_configured = bool(app.config.get("SQLALCHEMY_DATABASE_URI"))

    # Database initialization is conditional.
    if database_configured:
        db.init_app(app)

        migrate.init_app(
            app,
            db,
            compare_type=True,
        )

    # Record database initialization state.
    app.config["DATABASE_ENABLED"] = database_configured

    # Authentication
    jwt.init_app(app)

    # Validation and serialization
    ma.init_app(app)

    # Cross-origin resource sharing
    cors.init_app(
        app,
        resources={
            r"/api/.*": {
                "origins": app.config["CORS_ORIGINS"],
                "methods": [
                    "GET",
                    "POST",
                    "PUT",
                    "PATCH",
                    "DELETE",
                    "OPTIONS",
                ],
                "allow_headers": [
                    "Content-Type",
                    "Authorization",
                ],
                "supports_credentials": False,
            }
        },
    )

    # Request rate limiting
    limiter.init_app(app)
