# Architecture decisions

| Decision | Rationale | Status / trade-off |
|---|---|---|
| Flask modular monolith | Simple local development and clear module boundaries | Implemented foundation; scaling later |
| React JavaScript | Existing frontend and user-selected stack | Prototype; integration pending |
| Application factory and Blueprints | Configurable apps and versioned routes | Implemented |
| PostgreSQL/PostGIS in Docker, pgAdmin | Relational integrity and geographic queries without native installation | User-selected Docker approach; Stage 2 pending |
| SQLAlchemy, Alembic/Flask-Migrate, Psycopg 3 | ORM, migrations and database driver | Extensions installed; actual migrations pending |
| JWT header authentication and Argon2id | Token-based APIs and password hashing | JWT infrastructure implemented; auth and hashing workflow pending |
| Marshmallow | Request validation and serialization | Extension initialized |
| UUID request tracing and JSON console logs | Correlation and machine-readable events | Implemented; shared logger isolation pending |
| SQLite test fixtures | Fast isolated foundation tests | Implemented; not a PostgreSQL substitute |
| Endpoint-specific rate limits | Flexible policy per endpoint | Infrastructure verified; no global default |
| Two ML models plus deterministic matching/allocation | Limit MVP complexity and preserve explainability | Models independently developed; integration pending |
| Agent orchestration after core services | Avoid duplicating business rules | Planned; framework selection not final |

Deferred options: Redis, Celery, LangGraph, OR-Tools and real-time transport when requirements justify them. Production storage, deployment topology, schema and security controls require further decisions.
