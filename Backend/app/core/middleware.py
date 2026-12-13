"""Request lifecycle middleware for FoodBridge AI."""

from time import perf_counter
from uuid import uuid4

from flask import Flask, Response, g, request


def register_middleware(app: Flask) -> None:
    """Register application request lifecycle hooks."""

    @app.before_request
    def initialize_request() -> None:
        """Initialize request tracing."""

        g.request_id = str(uuid4())
        g.request_started_at = perf_counter()

    @app.after_request
    def finalize_request(response: Response) -> Response:
        """Attach tracing information and log requests."""

        request_id = getattr(g, "request_id", None)

        if request_id is not None:
            response.headers["X-Request-ID"] = request_id

        started_at = getattr(
            g,
            "request_started_at",
            None,
        )

        duration_ms = (
            round(
                (perf_counter() - started_at) * 1000,
                3,
            )
            if started_at is not None
            else None
        )

        app.logger.info(
            "HTTP request completed.",
            extra={
                "event": "http_request",
                "method": request.method,
                "endpoint": request.endpoint or "unmatched",
                "status_code": response.status_code,
                "duration_ms": duration_ms,
            },
        )

        return response
