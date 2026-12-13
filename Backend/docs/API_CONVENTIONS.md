# API conventions

Base prefix `/api/v1`. JSON responses, UTC ISO 8601 timestamps, server-generated UUID request IDs in response body and X-Request-ID header.

## Implemented endpoints
| Method | Path | Behavior |
|---|---|---|
| GET | /api/v1/health | 200, UP or DEGRADED |
| GET | /api/v1/health/live | 200, application UP |
| GET | /api/v1/health/ready | 200 when ready; otherwise 503 SERVICE_NOT_READY |
| GET | /api/v1/health/version | 200, application, application_version, api_version |

Flask also registers a static route. Health data contains status, ready and components (application and database). Database status is UP, DOWN or NOT_CONFIGURED; available is boolean; response_time_ms appears on successful checks. Readiness failure places health data in error.details. Health success indicates retrieval, not readiness.

Success envelope example:
```json
{"success":true,"message":"Application is running.","data":{"status":"UP","name":"FoodBridge AI"},"timestamp":"2026-12-08T12:00:00+00:00","request_id":"dc2eb30d-45e3-432a-a10e-583c9a69af18"}
```
Error envelope: success=false, message, error={code,details}, timestamp, request_id. Details may be null. HTTP error mappings:

| Status | Code |
|---|---|
| 400 | BAD_REQUEST |
| 401 | UNAUTHORIZED |
| 403 | FORBIDDEN |
| 404 | NOT_FOUND |
| 405 | METHOD_NOT_ALLOWED |
| 409 | CONFLICT |
| 413 | PAYLOAD_TOO_LARGE |
| 415 | UNSUPPORTED_MEDIA_TYPE |
| 422 | VALIDATION_ERROR |
| 429 | RATE_LIMIT_EXCEEDED |
| 500 | INTERNAL_SERVER_ERROR |
| 503 | SERVICE_UNAVAILABLE / SERVICE_NOT_READY |

JWT callbacks return 401 with TOKEN_REQUIRED, INVALID_TOKEN, TOKEN_EXPIRED, TOKEN_REVOKED or FRESH_TOKEN_REQUIRED. Revocation enforcement is not implemented. HTTP exception headers are preserved. Unexpected exception details are hidden; custom messages and schema details must be client-safe. Future APIs will use ownership checks and RBAC. CORS is not authentication; X-Request-ID is not yet explicitly exposed to cross-origin browser JavaScript.
