---
name: foodbridge-backend
description: Develop FoodBridge AI Flask APIs, business logic, matching, demand, allocation, or PostgreSQL-backed services. Use when implementing an assigned backend change.
---

# FoodBridge backend development

Read root `AGENTS.md` and inspect the affected module, callers, schemas, and checks first.
Implement only the assigned behavior; explain significant design decisions briefly.

## Locate the existing behavior
- Factory and extensions: `Backend/app/__init__.py` and `app/extensions.py`.
- Feature modules: `Backend/app/modules/`; reuse services and Marshmallow schemas.
- Matching logic: `app/modules/allocation/matching.py`.
- Effective demand: `app/modules/allocation/demand.py`.
- Nearby candidates: `app/modules/allocation/geospatial.py`.
- Inspect `app/models.py` exports and the owning model module before database edits.
- Inspect related `Backend/migrations/versions/` files when schema behavior matters.

## Implement within existing contracts
- Use minimal, type-correct, understandable code and necessary dependencies only.
- Follow route-to-service calls, `roles_required`, and current-user access checks.
- Use `app/core/responses.py` helpers and typed `app/core/exceptions.py` errors.
- Preserve existing field names, units, serialization, and error semantics.
- Keep matching discovery/scoring separate from persistent allocation modifications.
- Inspect existing transaction ownership before adding flushes, locks, or commits.
- Preserve reservation uniqueness, capacity limits, and donation/allocation lifecycles.
- Revalidate expiry, urgency, and NGO capacity inside allocation write boundaries.
- Keep PostGIS proximity distinct from road travel estimates.
- Reuse `app/ml/loader.py`; preserve both models' validated inputs and outputs.
- The recorded scoring weights are demand 0.45, proximity 0.35, compatibility 0.20.
- Do not alter scoring weights, inference contracts, or unrelated behavior incidentally.

## Finish the focused change
- Inspect the diff for unrelated refactoring and unintended contract changes.
- Use `foodbridge-verify` for focused validation and relevant regression checks.
- Report changed files, the important decision, and any remaining limitation.
