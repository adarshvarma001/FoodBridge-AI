"""Centralized configuration for FoodBridge AI."""

import math
import os
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parents[1]


def get_bool(name: str, default: bool = False) -> bool:
    """Read and validate a boolean environment variable."""

    value = os.getenv(name)

    if value is None:
        return default

    normalized = value.strip().lower()

    if normalized in {"true", "1", "yes", "on"}:
        return True

    if normalized in {"false", "0", "no", "off"}:
        return False

    raise ValueError(f"{name} must be a valid boolean.")


def get_int(
    name: str,
    default: int,
    minimum: int = 1,
    maximum: int | None = None,
) -> int:
    """Read and validate an integer environment variable."""

    value = int(os.getenv(name, str(default)))

    if value < minimum:
        raise ValueError(f"{name} must be at least {minimum}.")

    if maximum is not None and value > maximum:
        raise ValueError(f"{name} must not exceed {maximum}.")

    return value


def get_list(name: str, default: str = "") -> list[str]:
    """Read a comma-separated environment variable."""

    return [
        item.strip() for item in os.getenv(name, default).split(",") if item.strip()
    ]


class BaseConfig:
    """Shared application configuration."""

    @classmethod
    def settings(cls) -> dict:
        """Build configuration from environment variables."""

        return {
            # Application
            "APP_NAME": os.getenv("APP_NAME", "FoodBridge AI"),
            "APP_VERSION": os.getenv("APP_VERSION", "1.0.0"),
            "API_VERSION": os.getenv("API_VERSION", "v1"),
            # Server
            "APP_HOST": os.getenv("APP_HOST", "127.0.0.1"),
            "APP_PORT": get_int("APP_PORT", 5000, 1, 65535),
            "DEBUG": False,
            "TESTING": False,
            # Optional LLM connectivity; never contacted during startup.
            "GROQ_API_KEY": os.getenv("GROQ_API_KEY", ""),
            "GROQ_MODEL": os.getenv("GROQ_MODEL", "openai/gpt-oss-20b"),
            "GROQ_TIMEOUT_SECONDS": os.getenv("GROQ_TIMEOUT_SECONDS", "20"),
            "GROQ_MAX_RETRIES": os.getenv("GROQ_MAX_RETRIES", "1"),
            "GROQ_MAX_COMPLETION_TOKENS": os.getenv(
                "GROQ_MAX_COMPLETION_TOKENS", "1024"
            ),
            "GROQ_TEMPERATURE": os.getenv("GROQ_TEMPERATURE", "0.1"),
            # Security
            "SECRET_KEY": os.getenv("SECRET_KEY"),
            "JWT_SECRET_KEY": os.getenv("JWT_SECRET_KEY"),
            "JWT_ACCESS_TOKEN_EXPIRES": timedelta(
                minutes=get_int("JWT_ACCESS_TOKEN_MINUTES", 30)
            ),
            "JWT_REFRESH_TOKEN_EXPIRES": timedelta(
                days=get_int("JWT_REFRESH_TOKEN_DAYS", 7)
            ),
            "JWT_TOKEN_LOCATION": ["headers"],
            # Database
            "SQLALCHEMY_DATABASE_URI": os.getenv("DATABASE_URL") or None,
            "SQLALCHEMY_TRACK_MODIFICATIONS": False,
            # CORS
            "CORS_ORIGINS": get_list(
                "CORS_ORIGINS",
                "http://localhost:3000,http://127.0.0.1:3000",
            ),
            # Logging
            "LOG_LEVEL": os.getenv("LOG_LEVEL", "INFO").upper(),
            # Request limits
            "MAX_CONTENT_LENGTH": get_int("MAX_CONTENT_LENGTH_MB", 10) * 1024 * 1024,
            # Rate limiting
            "RATELIMIT_STORAGE_URI": os.getenv(
                "RATELIMIT_STORAGE_URI",
                "memory://",
            ),
        }


class DevelopmentConfig(BaseConfig):
    """Local development configuration."""

    @classmethod
    def settings(cls) -> dict:
        config = super().settings()

        config.update(
            APP_ENV="development",
            DEBUG=get_bool("APP_DEBUG", False),
            LOG_LEVEL=os.getenv("LOG_LEVEL", "DEBUG").upper(),
        )

        return config


class TestingConfig(BaseConfig):
    """Isolated automated testing configuration."""

    @classmethod
    def settings(cls) -> dict:
        config = super().settings()

        config.update(
            APP_ENV="testing",
            TESTING=True,
            DEBUG=False,
            SECRET_KEY="foodbridge-testing-only-flask-secret-key-v1",
            JWT_SECRET_KEY="foodbridge-testing-only-jwt-signing-key-v1",
            SQLALCHEMY_DATABASE_URI=(
                os.getenv("TEST_DATABASE_URL") or "sqlite:///:memory:"
            ),
            LOG_LEVEL="WARNING",
            RATELIMIT_STORAGE_URI="memory://",
        )

        return config


class ProductionConfig(BaseConfig):
    """Production application configuration."""

    @classmethod
    def settings(cls) -> dict:
        config = super().settings()

        config.update(
            APP_ENV="production",
            DEBUG=False,
            TESTING=False,
            LOG_LEVEL="INFO",
            CORS_ORIGINS=get_list("CORS_ORIGINS"),
        )

        return config


CONFIG_MAP = {
    "development": DevelopmentConfig,
    "testing": TestingConfig,
    "production": ProductionConfig,
}


def load_config(
    environment: str | None = None,
) -> dict:
    """Load the selected application configuration."""

    load_dotenv(
        BASE_DIR / ".env",
        override=False,
    )

    selected = (
        (
            environment
            if environment is not None
            else os.getenv("APP_ENV", "development")
        )
        .strip()
        .lower()
    )

    if selected not in CONFIG_MAP:
        raise ValueError(f"Unsupported application environment: {selected}")

    return CONFIG_MAP[selected].settings()


def validate_config(config: dict) -> None:
    """Validate security and environment settings."""

    validate_groq_config(config)
    environment = config["APP_ENV"]

    if environment not in CONFIG_MAP:
        raise ValueError("Invalid application environment.")

    if config["LOG_LEVEL"] not in {
        "DEBUG",
        "INFO",
        "WARNING",
        "ERROR",
        "CRITICAL",
    }:
        raise ValueError("Invalid LOG_LEVEL.")

    if environment == "testing":
        return

    for key in ("SECRET_KEY", "JWT_SECRET_KEY"):
        value = config.get(key)

        if not isinstance(value, str) or len(value) < 32:
            raise ValueError(f"{key} must contain at least 32 characters.")

    if config["SECRET_KEY"] == config["JWT_SECRET_KEY"]:
        raise ValueError("Flask and JWT secrets must be different.")

    if environment == "production":
        if config["DEBUG"] or config["TESTING"]:
            raise ValueError("Debug and testing modes are forbidden in production.")

        database_uri = config.get("SQLALCHEMY_DATABASE_URI")

        if not database_uri or not database_uri.startswith("postgresql+psycopg://"):
            raise ValueError(
                "Production requires a PostgreSQL database URL using Psycopg."
            )

        origins = config["CORS_ORIGINS"]

        if not origins or "*" in origins:
            raise ValueError("Production requires explicit CORS origins.")

        if config["RATELIMIT_STORAGE_URI"] == "memory://":
            raise ValueError("Production requires shared rate-limit storage.")


def validate_groq_config(config: dict) -> None:
    """Normalize optional Groq settings without revealing supplied values."""
    for name, default, minimum, maximum, integer in (
        ("GROQ_TIMEOUT_SECONDS", 20, 0.1, 120, False),
        ("GROQ_MAX_RETRIES", 1, 0, 1, True),
        ("GROQ_MAX_COMPLETION_TOKENS", 1024, 1, 65536, True),
        ("GROQ_TEMPERATURE", 0.1, 0, 2, False),
    ):
        value = config.get(name, default)
        try:
            number = float(value)
            if isinstance(value, bool) or not math.isfinite(number):
                raise ValueError
            if not minimum <= number <= maximum or (
                integer and not number.is_integer()
            ):
                raise ValueError
        except (ValueError, TypeError, OverflowError):
            raise ValueError(f"Invalid {name} configuration.") from None
        config[name] = int(number) if integer else number
    model = config.get("GROQ_MODEL", "openai/gpt-oss-20b")
    if (
        not isinstance(model, str)
        or not model.strip()
        or any(c.isspace() for c in model)
    ):
        raise ValueError("Invalid GROQ_MODEL configuration.")
    config["GROQ_MODEL"] = model
    key = config.get("GROQ_API_KEY")
    if key is not None and not isinstance(key, str):
        raise ValueError("Invalid GROQ_API_KEY configuration.")
