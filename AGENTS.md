# FoodBridge AI — Codex guidance

## Project and scope
- FoodBridge AI is a final-year academic MVP.
- Preserve the established Flask backend and React frontend architecture.
- Prefer reliable, maintainable code over enterprise-scale complexity.
- Implement only the task explicitly assigned in the current conversation.
- Inspect relevant code and callers before editing; make minimal, focused changes.
- Prefer existing dependencies and avoid speculative refactoring or abstractions.
- Add documentation and tests only when they provide necessary new coverage or guidance.
- Preserve backward compatibility where practical.

## Local development and Git policy
- All development is local by default.
- Do not automatically stage, commit, push, create branches, or open pull requests.
- Git status, diff, log, and other read-only inspection commands are allowed.
- After each task, run relevant local verification and report the result.
- GitHub updates require explicit user authorization for a checkpoint following final verification.
- The preferred major checkpoint is after the complete project passes final end-to-end testing.
- Task completion, passing checks, and handoff requests never authorize a push.
- Authorization for an earlier checkpoint does not authorize later Git mutations or GitHub updates.

## Environment
- Project root: `D:\FY Project`.
- Backend working directory: `D:\FY Project\Backend`.
- Python: `D:\FY Project\Backend\.venv\Scripts\python.exe` (3.11.9).
- From Backend, use `& .\.venv\Scripts\python.exe` in PowerShell.
- Docker and PostgreSQL/PostGIS are already configured.
- Compose configuration: `Infrastructure/docker/compose.yaml`.
- Do not print `.env` contents, credentials, tokens, or private configuration.
- Do not reset PostgreSQL, delete project data, or remove Docker volumes.

## Backend conventions
- Use Flask, SQLAlchemy 2.x, Flask-Migrate, and PostgreSQL/PostGIS.
- Application factory: `Backend/app/__init__.py:create_app`.
- Shared extensions: `Backend/app/extensions.py`; model exports: `app/models.py`.
- Feature code lives under `Backend/app/modules/`; inspect the actual module layout.
- Reuse existing business services instead of duplicating business rules in routes.
- Follow existing `routes.py`, `schemas.py`, and `services.py` where present.
- Matching, effective demand, and geospatial helpers live in `app/modules/allocation/`.
- Do not confuse that module with `allocations/` or the `matching/` placeholder.
- Reuse JWT authentication and `app/modules/auth/decorators.py:roles_required`.
- Enforce active-user, role, ownership, and NGO access rules in applicable services.
- Validate request bodies, query parameters, UUIDs, bounds, and finite numeric values.
- Reuse Marshmallow schemas and established validation patterns.
- Return `app/core/responses.py:success_response` from API routes.
- Raise typed exceptions from `app/core/exceptions.py` for consistent error handling.
- Preserve response envelopes, status codes, error codes, and request IDs.
- Keep code type-correct and understandable; do not add dependencies without need.

## ML contracts
- Preserve both trained models and their inference contracts.
- Shared loading entry point: `Backend/app/ml/loader.py`.
- Urgency artifact: `Backend/ml_artifacts/urgency/foodbridge_urgency_model.pkl`.
- Urgency contract: `foodbridge_urgency_v1_scaled`; preserve eligibility validation.
- Demand package: `Backend/ml_artifacts/ngo_demand/foodbridge_ngo_demand_v1/`.
- Preserve demand model metadata, preprocessing, validation, and deployment checksums.
- Preserve training and inference source under `ML/` and safe trained artifacts.
- Never invent inference results or substitute mocked production database behavior.
- Do not retrain, replace, or change model contracts unless explicitly assigned.

## Allocation correctness
- Use database transactions for allocation modifications and roll back failures.
- Preserve existing transaction ownership; do not add unexpected service commits.
- Prevent duplicate reservations and over-allocation, including concurrent writes.
- Revalidate urgency, food expiry, NGO eligibility, demand, and capacity before allocation.
- Reuse effective-demand calculations, including inventory and incoming reservations.
- Maintain correct donation and allocation lifecycle transitions.
- Keep geospatial straight-line distances distinct from road travel distances or times.
- Preserve numeric units, timezone-aware timestamps, and deterministic results.
- Handle invalid input, authorization failures, conflicts, and unavailable models consistently.

## Frontend boundary
- Frontend uses React.js with JavaScript/JSX, not TypeScript.
- Preserve Vite, Tailwind CSS, and existing routing and component patterns.
- Do not modify Frontend until frontend integration is explicitly assigned.
- Preserve `package.json` and `package-lock.json`; avoid unrelated dependency changes.

## Verification
- Use the existing Backend virtual environment; run commands from Backend.
- Run focused pytest tests or relevant `scripts/verify_*.py` checks while implementing.
- Read verification scripts before execution, especially their database writes and cleanup.
- Use savepoints and outer transaction rollback for real PostgreSQL fixtures.
- Ensure cleanup runs on exceptions; never rely on destructive resets for isolation.
- Existing pytest fixtures use SQLite for framework tests; they do not prove PostGIS behavior.
- Run Ruff and relevant regression checks before completion.
- Typical commands: `& .\.venv\Scripts\python.exe -m pytest tests/unit/<test_file>.py`.
- Ruff: `& .\.venv\Scripts\python.exe -m ruff check app scripts tests`.
- Database checks: `-m scripts.verify_allocation_demand` and `-m scripts.verify_geospatial`.
- `scripts/verify_matching.py` is empty at the recorded checkpoint; it verifies nothing.
- Run the complete pytest suite at completion when the scope warrants it.
- Do not repeatedly run the full suite when focused checks resolve the relevant risk.
- Never weaken tests to make them pass; report untested paths honestly.

## Output and repository hygiene
- Be concise; do not paste entire source files or large directory listings into chat.
- Do not repeatedly describe code already present or repeat routine command output.
- Report modified files, key decisions, exact test totals, blockers, and limitations.
- Preserve necessary detail for correctness and safety.
- Avoid exposing secrets in logs, test output, diffs, commits, or handoffs.
- Keep environments, caches, logs, private dumps, and generated temporary files out of Git.
- Preserve source, dependency manifests, migrations, safe configuration templates, and academic docs.

## Recorded task context
- Repository: `adarshvarma001/FoodBridge-AI`; branch: `main`.
- Completed checkpoint: `e4424028f0fc4980735e8f47b38ba94143f1fb5e` (through Task 7.5.6).
- Next development task: 7.5.7 Candidate Ranking and Matching Response.
- Recording that task is context only; begin implementation only when explicitly assigned.
