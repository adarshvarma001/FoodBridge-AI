"""Structured application logging for FoodBridge AI."""

import json
import logging
from datetime import UTC, datetime

from flask import Flask, g, has_request_context


class JsonFormatter(logging.Formatter):
    """Convert application log records into JSON."""

    def format(self, record: logging.LogRecord) -> str:
        """Format a log record."""

        payload = {
            "timestamp": datetime.fromtimestamp(
                record.created,
                tz=UTC,
            ).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }

        if has_request_context():
            payload["request_id"] = getattr(
                g,
                "request_id",
                None,
            )

        for field in (
            "event",
            "method",
            "endpoint",
            "status_code",
            "duration_ms",
        ):
            if hasattr(record, field):
                payload[field] = getattr(record, field)

        if record.exc_info:
            payload["exception_type"] = record.exc_info[0].__name__

        return json.dumps(
            payload,
            ensure_ascii=False,
            default=str,
        )


def configure_logging(app: Flask) -> None:
    """Configure structured application logging."""

    logger = app.logger

    logger.setLevel(app.config["LOG_LEVEL"])

    handler = logging.StreamHandler()

    handler.setFormatter(JsonFormatter())

    for existing_handler in list(logger.handlers):
        logger.removeHandler(existing_handler)

    logger.addHandler(handler)
    logger.propagate = False
