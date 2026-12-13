"""FoodBridge AI backend application factory."""

from collections.abc import Mapping
from typing import Any

from flask import Flask

from app import models as models
from app.config import load_config, validate_config
from app.core.error_handlers import (
    register_error_handlers,
    register_jwt_handlers,
)
from app.core.logging import configure_logging
from app.core.middleware import register_middleware
from app.extensions import init_extensions
from app.modules import register_blueprints


def create_app(
    config_overrides: Mapping[str, Any] | None = None,
    *,
    environment: str | None = None,
) -> Flask:
    """Create and configure a FoodBridge AI application."""

    app = Flask(__name__)

    config = load_config(environment)
    selected_environment = config["APP_ENV"]

    app.config.from_mapping(config)

    if config_overrides is not None:
        app.config.from_mapping(config_overrides)

    if app.config["APP_ENV"] != selected_environment:
        raise ValueError("APP_ENV cannot be changed through overrides.")

    validate_config(app.config)

    configure_logging(app)

    register_middleware(app)

    init_extensions(app)

    register_error_handlers(app)

    register_jwt_handlers()

    register_blueprints(app)

    return app
