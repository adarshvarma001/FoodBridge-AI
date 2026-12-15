# FoodBridge AI — Low-level design

This is the Stage 1 planning snapshot. The [current high-level design](HLD.md) and [API reference](../../Backend/API_REFERENCE.md) describe the implemented system.

## Implemented components
`create_app(config_overrides=None, *, environment=None)` loads and validates settings, configures logging, middleware, extensions and handlers, then registers Blueprints. `register_blueprints(app)` mounts health at /api/{API_VERSION}/health. `init_extensions(app)` conditionally initializes db and migrate, always initializes jwt, ma, cors and limiter.

`success_response(message,data=None,status_code=200)` and `error_response(message,error_code,status_code=400,details=None)` return Flask response/status tuples. `AppError` subclasses define status, code and default message. HTTPException handler preserves headers; unexpected exception handler returns generic 500. Middleware generates UUID and measures duration using perf_counter. JsonFormatter emits UTC timestamp, level, logger, message, request ID and selected event fields; exception type only for exception metadata.

Health service functions: check_application(), check_database(), get_health_status(), get_version_information(). Database probe executes SELECT 1 and catches SQLAlchemyError. Routes expose health, live, ready and version.

## Planned module layout
Each business module may contain routes.py, schemas.py, services.py, repositories.py, models.py, constants.py and exceptions.py as needed. Routes handle transport, schemas validate, services enforce business rules and own transactions, repositories perform persistence without independent commits. Models define constraints and relationships. Agents invoke services with auditable workflow IDs.

## Preliminary database entities
users, roles, permissions, role_permissions, refresh_sessions; donor_profiles, ngo_profiles, volunteer_profiles, addresses, cities; donations, donation_items, donation_status_history; ngo_inventory, ngo_daily_demand, ngo_capacity; urgency_predictions, demand_predictions, model_versions; matching_runs, matching_candidates; allocations, allocation_items; delivery_tasks, volunteer_assignments, delivery_events; agent_workflows, agent_executions, agent_events; notifications, verification_requests, audit_logs. Schema and relationships are subject to Stage 2 design.

## Planned lifecycle
CREATED → VALIDATED → PRIORITIZED → MATCHED → ALLOCATION_RESERVED → NGO_ACCEPTED → VOLUNTEER_ASSIGNED → PICKED_UP → IN_TRANSIT → DELIVERED → COMPLETED. Alternative states include REJECTED, REVIEW_REQUIRED, CANCELLED, EXPIRED, MATCH_PENDING and DELIVERY_FAILED. Final transition rules and separate allocation/delivery states remain to be designed.

## ML integration contract (planned)
Validate urgency inputs and eligibility before prediction; derive time features from timestamps. Demand predicts gross next-day meals; unmet=max(0,demand-stock), recommended=max(0,min(demand,capacity)-stock). Recommendations are advisory until transactional reservation. Define model versions, artifact integrity checks and rounding policy before integration. No backend inference endpoints yet.
