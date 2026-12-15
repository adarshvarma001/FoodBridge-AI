"""Application blueprint registration."""

from flask import Flask


def register_blueprints(app: Flask) -> None:
    """Register application API blueprints."""
    from app.modules.admin.routes import admin_bp
    from app.modules.agents.routes import agents_bp
    from app.modules.allocation.routes import allocation_bp
    from app.modules.auth.routes import auth_bp
    from app.modules.delivery.routes import delivery_bp
    from app.modules.donations.routes import donations_bp
    from app.modules.donors.routes import donors_bp
    from app.modules.health.routes import health_bp
    from app.modules.inventory.routes import inventory_bp
    from app.modules.locations.routes import locations_bp
    from app.modules.ngos.routes import ngos_bp
    from app.modules.notifications.routes import notifications_bp
    from app.modules.predictions.routes import predictions_bp
    from app.modules.users.routes import users_bp
    from app.modules.volunteers.routes import volunteers_bp

    api_prefix = f"/api/{app.config['API_VERSION']}"
    app.register_blueprint(notifications_bp, url_prefix=f"{api_prefix}/notifications")
    app.register_blueprint(agents_bp, url_prefix=f"{api_prefix}/agents")
    app.register_blueprint(delivery_bp, url_prefix=f"{api_prefix}/deliveries")

    app.register_blueprint(allocation_bp, url_prefix=f"{api_prefix}/allocations")

    app.register_blueprint(
        health_bp,
        url_prefix=f"{api_prefix}/health",
    )

    app.register_blueprint(
        auth_bp,
        url_prefix=f"{api_prefix}/auth",
    )

    app.register_blueprint(
        users_bp,
        url_prefix=f"{api_prefix}/users",
    )

    app.register_blueprint(
        locations_bp,
        url_prefix=f"{api_prefix}/locations",
    )

    app.register_blueprint(
        donors_bp,
        url_prefix=f"{api_prefix}/donors",
    )

    app.register_blueprint(
        ngos_bp,
        url_prefix=f"{api_prefix}/ngos",
    )

    app.register_blueprint(
        volunteers_bp,
        url_prefix=f"{api_prefix}/volunteers",
    )

    app.register_blueprint(
        admin_bp,
        url_prefix=f"{api_prefix}/admin",
    )

    app.register_blueprint(
        donations_bp,
        url_prefix=f"{api_prefix}/donations",
    )

    app.register_blueprint(
        predictions_bp,
        url_prefix=f"{api_prefix}/predictions",
    )

    app.register_blueprint(
        inventory_bp,
        url_prefix=f"{api_prefix}/inventory",
    )
