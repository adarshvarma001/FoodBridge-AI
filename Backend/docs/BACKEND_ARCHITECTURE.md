# Backend architecture

## Implemented foundation
Flask modular monolith using an application factory and versioned Blueprints. `app/config.py` loads environment settings; `app/extensions.py` centralizes extensions; `app/core/` owns response helpers, exceptions, logging and middleware. `app/modules/health/` contains routes and services. Only the health Blueprint is registered.

Factory sequence: create Flask app → load configuration → apply overrides → reject environment changes → validate → configure logging → register middleware → initialize extensions → register HTTP and JWT handlers → register Blueprints.

Request flow: UUID and timer → route → service → response or centralized error handler → request ID header and completion log. Health service uses `db.engine.connect()` and `SELECT 1`, catches SQLAlchemyError and measures latency. Liveness is independent of database connectivity.

## Extensions
SQLAlchemy and Flask-Migrate initialize only when a database URI exists; DATABASE_ENABLED indicates configuration, not connectivity. Migrate compares types. JWTManager, Marshmallow, CORS and Limiter initialize for all applications. CORS applies to /api/.*, allows configured origins and Content-Type/Authorization headers, and disables credentialed CORS. Limiter uses remote address with no default limits. Metadata defines ix, uq, ck, fk and pk naming patterns; check constraints require explicit names.

## Planned layers
Routes → schemas → services → repositories → SQLAlchemy models → PostgreSQL/PostGIS. Services own transaction boundaries. ML adapters and agents call services rather than duplicate business rules. No business models or migrations are implemented yet. Docker database infrastructure is Stage 2.
