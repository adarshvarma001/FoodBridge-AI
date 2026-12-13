"""Local development entry point for FoodBridge AI."""

from app import create_app


def main() -> None:
    """Start the local Flask development server."""

    app = create_app(environment="development")

    app.run(
        host=app.config["APP_HOST"],
        port=app.config["APP_PORT"],
        debug=app.config["DEBUG"],
    )


if __name__ == "__main__":
    main()
